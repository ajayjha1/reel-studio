"""Visual analysis with OpenCV. Frames are decoded + downscaled by ffmpeg (fast, any codec),
then scored per sample: scene-change distance, motion, sharpness, exposure, faces, focus point."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from core import ffmpeg, log
from core.config import settings

logger = log.get("analysis.video")

def probe_picture(file: Path) -> tuple[dict | None, list[float]]:
    """One ffmpeg pass: letterbox/pillarbox area (cropdetect) and camera cuts (scene score).
    Returns (active_area or None, cut times)."""
    import re
    thr = settings()["analysis"].get("ffmpeg_scene_threshold", 0.08)
    err = ffmpeg.run(["-i", str(file), "-an", "-vf",
                      f"cropdetect=limit=24:round=2:reset=0,scale=320:-2,select='gt(scene,{thr})',showinfo",
                      "-f", "null", "-"], desc="cropdetect+scenes")
    cuts = [float(t) for t in re.findall(r"pts_time:([\d.]+)", err)]
    crops = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", err)
    active = None
    if crops:
        w, h, x, y = map(int, crops[-1])
        info = ffmpeg.probe(file)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        W, H = int(v["width"]), int(v["height"])
        bars_y, bars_x = (H - h) / H, (W - w) / W
        if (bars_y > 0.06 or bars_x > 0.06) and w > 0.4 * W and h > 0.4 * H:
            active = {"x": x, "y": y, "w": w, "h": h}
    return active, cuts


def iter_frames(file: Path, width: int, height: int, fps: float, active: dict | None = None):
    """Yield (t, bgr_frame) sampled at `fps`, cropped to the active picture area, scaled to width x height."""
    pre = f"crop={active['w']}:{active['h']}:{active['x']}:{active['y']}," if active else ""
    cmd = [ffmpeg.binary("ffmpeg"), "-v", "error", "-nostdin", "-i", str(file), "-an",
           "-vf", f"fps={fps},{pre}scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = width * height * 3
    i = 0
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield i / fps, np.frombuffer(buf, np.uint8).reshape(height, width, 3)
            i += 1
    finally:
        proc.stdout.close()
        proc.wait()


def sample_frames(file: Path, meta: dict, progress: Callable[[float], None] | None = None,
                  speech_spans: list[tuple[float, float]] | None = None,
                  scene_cuts: list[float] | None = None) -> list[dict]:
    from analysis.faces import FaceDetector, assign_speakers, mouth_activity

    cfg = settings()["analysis"]
    sfps = cfg["sample_fps"]
    w = cfg["analysis_width"]
    act = meta.get("active_area")
    aw, ah = (act["w"], act["h"]) if act else (meta["width"], meta["height"])
    h = max(2, int(round(w * ah / aw / 2)) * 2)
    fw_ = max(w, int(cfg.get("face_width", 640)))  # faces/landmarks need more pixels than the other metrics
    fh_ = max(2, int(round(fw_ * ah / aw / 2)) * 2)
    detector = FaceDetector() if cfg.get("detect_faces", True) else None
    samples, prev_hist, prev_gray, prev_faces = [], None, None, None
    total = max(1, int(meta["duration"] * sfps))
    for t, big in iter_frames(file, fw_, fh_, sfps, act):
        frame = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA) if fw_ != w else big
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        s = {
            "t": round(t, 3),
            "cut": float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)) if prev_hist is not None else 0.0,
            "sharpness": float(cv2.Laplacian(gray, cv2.CV_64F).var()),
            "brightness": float(hsv[..., 2].mean() / 255),
            "saturation": float(hsv[..., 1].mean() / 255),
            "motion": 0.0, "fx": 0.5, "fy": 0.45, "faces": 0, "moving": False,
        }
        if prev_gray is not None:
            diff = cv2.absdiff(gray, prev_gray)
            s["motion"] = float(diff.mean() / 255)
            m = cv2.moments((diff > 25).astype(np.uint8))
            if m["m00"] > 0.002 * diff.size:  # enough moving pixels to trust the centroid
                s["fx"], s["fy"] = m["m10"] / m["m00"] / w, m["m01"] / m["m00"] / h
                s["moving"] = True
        if detector:
            faces = detector.detect(big)
            mouth_activity(cv2.cvtColor(big, cv2.COLOR_BGR2GRAY), faces, prev_faces)
            for f in faces:
                f["cx"], f["cy"] = (f["x"] + f["w"] / 2) / fw_, (f["y"] + f["h"] / 2) / fh_
            if faces:
                main = max(faces, key=lambda f: f["w"] * f["h"])
                s["faces"] = len(faces)
                s["fx"], s["fy"] = main["cx"], main["cy"]
                s["face_size"] = main["w"] / fw_
            s["_faces"] = faces
            prev_faces = faces
        samples.append(s)
        prev_hist, prev_gray = hist, gray
        if progress and len(samples) % 20 == 0:
            progress(min(1.0, len(samples) / total))
    if detector:
        spans = speech_spans or []
        speaking = (lambda t: any(a - 0.2 <= t <= b + 0.2 for a, b in spans)) if spans else (lambda t: True)
        assign_speakers(samples, speaking, scene_cuts or [])
        for s in samples:
            s.pop("_faces", None)
        logger.info("Faces via %s: %d%% of samples, active speaker found in %d%%", detector.kind,
                    100 * sum(1 for s in samples if s["faces"]) // max(1, len(samples)),
                    100 * sum(1 for s in samples if s.get("speaker")) // max(1, len(samples)))
    return samples


def detect_scenes(samples: list[dict], duration: float, extra_cuts: list[float] | None = None) -> list[dict]:
    """Shot boundaries = histogram jumps (big look changes) + ffmpeg scene-score cuts (camera angle changes)."""
    cfg = settings()["analysis"]
    cand = sorted([s["t"] for s in samples if s["cut"] > cfg["scene_threshold"]] + list(extra_cuts or []))
    cuts, last = [0.0], 0.0
    for t in cand:
        if t - last >= cfg["min_scene_len"] and duration - t >= cfg["min_scene_len"]:
            cuts.append(round(t, 3))
            last = t
    cuts.append(duration)
    scenes = []
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        if b - a < 0.05:
            continue
        inside = [s for s in samples if a <= s["t"] < b] or [min(samples, key=lambda s: abs(s["t"] - a))]
        best = max(inside, key=lambda s: s["sharpness"])
        scenes.append({
            "id": len(scenes), "start": round(a, 3), "end": round(b, 3), "duration": round(b - a, 3),
            "motion": round(float(np.mean([s["motion"] for s in inside])), 4),
            "sharpness": round(float(np.mean([s["sharpness"] for s in inside])), 2),
            "brightness": round(float(np.mean([s["brightness"] for s in inside])), 3),
            "faces": round(float(np.mean([s["faces"] > 0 for s in inside])), 3),
            "thumb_t": best["t"],
        })
    return scenes


def thumbnails(file: Path, scenes: list[dict], out_dir: Path, limit: int = 80) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    tw = settings()["analysis"]["thumb_width"]
    for sc in scenes[:limit]:
        out = out_dir / f"scene_{sc['id']:03d}.jpg"
        if not out.exists():
            try:
                ffmpeg.run(["-v", "error", "-ss", f"{sc['thumb_t']:.3f}", "-i", str(file), "-frames:v", "1",
                            "-vf", f"scale={tw}:-2", "-q:v", "4", str(out)], desc="thumbnail")
            except ffmpeg.FFmpegError as e:
                logger.warning("thumbnail failed for scene %s: %s", sc["id"], e)
                continue
        sc["thumb"] = out.as_posix()


def _norm(values: np.ndarray) -> np.ndarray:
    """Robust 0..1 scaling (5th..95th percentile) so scores are comparable across clips."""
    if len(values) == 0:
        return values
    lo, hi = np.percentile(values, 5), np.percentile(values, 95)
    if hi - lo < 1e-9:
        return np.full_like(values, 0.5, dtype=float)
    return np.clip((values - lo) / (hi - lo), 0, 1)


def windows(samples: list[dict], duration: float, energy: list[float], energy_hop: float,
            speech_spans: list[tuple[float, float]]) -> list[dict]:
    """Aggregate samples into fixed windows with normalized features used for highlight scoring."""
    win = settings()["analysis"]["window"]
    n = max(1, int(np.ceil(duration / win)))
    raw = []
    for i in range(n):
        a, b = i * win, min(duration, (i + 1) * win)
        inside = [s for s in samples if a <= s["t"] < b]
        if not inside:
            continue
        e = energy[int(a / energy_hop): max(int(a / energy_hop) + 1, int(b / energy_hop))] if energy else [0]
        speech = sum(max(0, min(b, y) - max(a, x)) for x, y in speech_spans) / max(b - a, 1e-6)
        face_samples = [s for s in inside if s["faces"]]
        focus = face_samples or inside
        raw.append({
            "start": round(a, 3), "end": round(b, 3),
            "motion": np.mean([s["motion"] for s in inside]),
            "sharpness": np.log1p(np.mean([s["sharpness"] for s in inside])),
            "exposure": 1 - min(1, abs(np.mean([s["brightness"] for s in inside]) - 0.5) * 2),
            "faces": len(face_samples) / len(inside),
            "audio": float(np.mean(e)) if len(e) else 0.0,
            "speech": min(1.0, speech),
            "max_cut": max(s["cut"] for s in inside),
            "fx": float(np.median([s["fx"] for s in focus])),
            "fy": float(np.median([s["fy"] for s in focus])),
        })
    if not raw:
        return []
    for key in ("motion", "sharpness", "audio"):
        vals = _norm(np.array([r[key] for r in raw], dtype=float))
        for r, v in zip(raw, vals):
            r[key] = v
    out = []
    for r in raw:
        out.append({k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v) for k, v in r.items()})
    return out
