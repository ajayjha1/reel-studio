"""Instagram cover image for a finished reel: best frame (sharp, well exposed, clear face) + hook title.
Text stays inside the centre 3:4 area because the profile grid crops covers to 3:4."""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from core import ffmpeg, log
from core.config import caption_preset

logger = log.get("cover")


def _clean_frame(c: dict, t_out: float, W: int, H: int, grade: dict) -> np.ndarray | None:
    """Frame from the SOURCE at output time t_out, with the clip's crop + grade but no captions/titles."""
    from analysis.analyze import load
    from core.config import resolve
    from rendering.render import grade_filters

    meta = load(c["source"])["metadata"]
    t_src = c["src_in"] + (t_out - c["start"]) * c["speed"]
    act, r, a = meta.get("active_area"), c["reframe"], W / H
    vf = [f"crop={act['w']}:{act['h']}:{act['x']}:{act['y']}"] if act else []
    if r["mode"] == "crop":
        vf += [f"crop=w='min(iw,ih*{a:.6f})':h='min(ih,iw/{a:.6f})':x='max(0,min(iw-ow,iw*{r['fx']:.4f}-ow/2))'"
               f":y='max(0,min(ih-oh,ih*{r['fy']:.4f}-oh/2))'", f"scale={W}:{H}:flags=lanczos"]
    else:
        vf += [f"scale={W}:{H}:force_original_aspect_ratio=decrease", f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"]
    if c["zoom"]["type"] == "punch" and c["zoom"]["amount"] > 0:
        z = 1 + c["zoom"]["amount"]
        vf += [f"crop=iw/{z:.4f}:ih/{z:.4f}", f"scale={W}:{H}:flags=lanczos"]
    vf += grade_filters({**grade, "grain": 0}) + ["format=bgr24"]
    out = subprocess.run([ffmpeg.binary("ffmpeg"), "-v", "error", "-ss", f"{t_src:.3f}", "-i", str(resolve(c["source"])),
                          "-frames:v", "1", "-vf", ",".join(vf), "-f", "rawvideo", "-"], capture_output=True)
    if len(out.stdout) < W * H * 3:
        return None
    return np.frombuffer(out.stdout[: W * H * 3], np.uint8).reshape(H, W, 3)


def make_cover(video: Path, tl: dict, out: Path, samples: int = 24) -> Path:
    from analysis.faces import FaceDetector

    info = ffmpeg.probe(video)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    W, H = int(v["width"]), int(v["height"])
    det = FaceDetector()
    best, best_score = None, -1.0
    for t in np.linspace(0.4, max(0.5, tl["duration"] - 0.5), samples):
        c = next((c for c in tl["clips"] if c["start"] <= t < c["start"] + c["length"]), None)
        if c is None:
            continue
        img = _clean_frame(c, float(t), W, H, tl["grade"])
        if img is None:
            continue
        small = cv2.resize(img, (W // 3, H // 3), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        sharp = min(1.0, np.log1p(cv2.Laplacian(gray, cv2.CV_64F).var()) / 8)
        expo = 1 - min(1.0, abs(gray.mean() / 255 - 0.45) * 2)
        face = 0.0
        faces = det.detect(small)
        if faces:
            f = max(faces, key=lambda f: f["w"])
            cx, cy = (f["x"] + f["w"] / 2) / small.shape[1], (f["y"] + f["h"] / 2) / small.shape[0]
            size = f["w"] / small.shape[1]
            # big, centred, upper half, looking at the camera
            face = min(1.0, size * 4) * (1 - abs(cx - 0.5)) * (1 - abs(cy - 0.4)) * f.get("frontal", 0.7)
        score = 0.3 * sharp + 0.2 * expo + 0.5 * face
        if score > best_score:
            best, best_score = img, score
    if best is None:
        raise RuntimeError("Could not extract any frame for the cover")
    cover = Image.fromarray(cv2.cvtColor(best, cv2.COLOR_BGR2RGB)).convert("RGBA")
    title = next((t["text"] for t in tl.get("titles", []) if t["start"] < 3), None)
    if title:
        from rendering.captions import render_block
        preset = {**caption_preset("bold"), "size": 0.07, "highlight": None, "words": 99}
        block = render_block(title.split(), preset, int(W * 0.85), H, None)
        # keep text inside the 3:4 profile-grid crop (12.5%..87.5% of height) and off the face
        top_lim, bot_lim, margin = int(H * 0.14), int(H * 0.86), int(H * 0.02)
        y = top_lim
        faces = det.detect(cv2.resize(best, (W // 3, H // 3), interpolation=cv2.INTER_AREA))
        if faces:
            f = max(faces, key=lambda f: f["w"])
            f_top, f_bot = int(f["y"] * 3 - f["h"] * 0.6), int((f["y"] + f["h"]) * 3 + f["h"] * 0.3)
            if f_top - margin - block.height >= top_lim:
                y = f_top - margin - block.height  # above the head
            elif f_bot + margin + block.height <= bot_lim:
                y = max(f_bot + margin, int(H * 0.55))  # below the face, on the body
            else:
                y = bot_lim - block.height
        cover.alpha_composite(block, ((W - block.width) // 2, y))
    cover.convert("RGB").save(out, quality=92)
    logger.info("Cover saved: %s", out.name)
    return out
