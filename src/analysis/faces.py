"""Face detection (YuNet DNN, Haar fallback) and active-speaker detection.

YuNet gives face boxes + 5 landmarks (eyes, nose, mouth corners). Active speaker = the face whose
mouth region changes most between samples (head motion compensated via the eye region), counted
only while the transcript says someone is speaking, then smoothed over time.
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

import cv2
import numpy as np

from core import log
from core.config import path, settings

logger = log.get("analysis.faces")

MODEL_NAME = "face_detection_yunet_2023mar.onnx"
MODEL_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")


def _model_path() -> Path | None:
    p = path("assets") / "models" / MODEL_NAME
    if p.exists() and p.stat().st_size > 100_000:
        return p
    url = settings()["analysis"].get("face_model_url", MODEL_URL)
    if not url:
        return None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Downloading YuNet face model (~230 KB) to %s", p)
        tmp = p.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(p)
        return p
    except OSError as e:
        logger.warning("YuNet download failed (%s); falling back to Haar cascades", e)
        return None


class FaceDetector:
    def __init__(self):
        self.yunet = None
        self.size = None
        model = _model_path()
        if model and hasattr(cv2, "FaceDetectorYN"):
            self.yunet = cv2.FaceDetectorYN.create(str(model), "", (320, 320), score_threshold=0.6,
                                                   nms_threshold=0.3, top_k=20)
        else:
            self.haar = [cv2.CascadeClassifier(cv2.data.haarcascades + n)
                         for n in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml")]
        self.kind = "yunet" if self.yunet else "haar"

    def detect(self, bgr: np.ndarray) -> list[dict]:
        """Faces as dicts: x, y, w, h, score, mouth (x0,y0,x1,y1) | None, eyes (x0,y0,x1,y1) | None."""
        h, w = bgr.shape[:2]
        if self.yunet is not None:
            if self.size != (w, h):
                self.yunet.setInputSize((w, h))
                self.size = (w, h)
            _, res = self.yunet.detect(bgr)
            out = []
            for f in (res if res is not None else []):
                x, y, fw, fh = f[:4]
                rex, rey, lex, ley, _, _, rmx, rmy, lmx, lmy = f[4:14]
                mw = max(4.0, abs(lmx - rmx))
                mcx, mcy = (lmx + rmx) / 2, (lmy + rmy) / 2
                ew = max(4.0, abs(lex - rex))
                out.append({
                    "x": float(x), "y": float(y), "w": float(fw), "h": float(fh), "score": float(f[14]),
                    # mouth-corner spacing vs face width: ~0.4 facing camera, ~0.2 or less turned away
                    "frontal": float(min(1.0, mw / max(1.0, fw) / 0.38)),
                    "mouth": (mcx - 0.75 * mw, mcy - 0.45 * mw, mcx + 0.75 * mw, mcy + 0.6 * mw),
                    "eyes": ((rex + lex) / 2 - 0.8 * ew, (rey + ley) / 2 - 0.35 * ew,
                             (rex + lex) / 2 + 0.8 * ew, (rey + ley) / 2 + 0.35 * ew),
                })
            return out
        g = cv2.equalizeHist(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
        side = max(14, w // 24)
        kw = dict(scaleFactor=1.12, minNeighbors=5, minSize=(side, side))
        found = list(self.haar[0].detectMultiScale(g, **kw)) + list(self.haar[1].detectMultiScale(g, **kw))
        found += [(w - x - fw, y, fw, fh) for x, y, fw, fh in self.haar[1].detectMultiScale(cv2.flip(g, 1), **kw)]
        out = []
        for x, y, fw, fh in sorted(found, key=lambda f: -f[2] * f[3]):
            if all(abs(x + fw / 2 - (o["x"] + o["w"] / 2)) > o["w"] / 2 for o in out):
                out.append({"x": float(x), "y": float(y), "w": float(fw), "h": float(fh), "score": 0.5,
                            "frontal": 0.7,
                            "mouth": (x + 0.25 * fw, y + 0.65 * fh, x + 0.75 * fw, y + 0.95 * fh),
                            "eyes": (x + 0.15 * fw, y + 0.25 * fh, x + 0.85 * fw, y + 0.5 * fh)})
        return out


def _roi(gray: np.ndarray, box, size=(32, 16)) -> np.ndarray | None:
    if box is None:
        return None
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    H, W = gray.shape
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None
    return cv2.resize(gray[y0:y1, x0:x1], size, interpolation=cv2.INTER_AREA).astype(np.float32)


def mouth_activity(gray: np.ndarray, faces: list[dict], prev: list[dict] | None) -> None:
    """Annotate faces with 'activity' (0..1): mouth change vs the same face in the previous sample."""
    for f in faces:
        f["_m"], f["_e"] = _roi(gray, f["mouth"]), _roi(gray, f["eyes"])
        face = _roi(gray, (f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]), (48, 48))
        # in-focus faces are almost always the subject; blurry foreground shoulders/heads are not
        f["sharp"] = float(cv2.Laplacian(face, cv2.CV_32F).var()) if face is not None else 0.0
        f["activity"] = 0.0
        if not prev:
            continue
        cx = f["x"] + f["w"] / 2
        match = min(prev, key=lambda p: abs(p["x"] + p["w"] / 2 - cx), default=None)
        if match is None or abs(match["x"] + match["w"] / 2 - cx) > 0.5 * f["w"]:
            continue
        if f["_m"] is None or match.get("_m") is None:
            continue
        md = float(np.abs(f["_m"] - match["_m"]).mean())
        ed = float(np.abs(f["_e"] - match["_e"]).mean()) if f["_e"] is not None and match.get("_e") is not None else 0.0
        f["activity"] = max(0.0, md - 0.8 * ed) / 255.0


def assign_speakers(samples: list[dict], speaking: callable, scene_cuts: list[float]) -> None:
    """Pick the active speaker per sample with temporal smoothing (±window samples, same shot only).
    Sets s['speaker'] = (fx, fy) or None."""
    win = 3
    shot = np.searchsorted(np.array(scene_cuts or [0.0]), [s["t"] for s in samples], side="right")
    raw = []
    for s in samples:
        faces = s.get("_faces", [])
        top_sharp = max((f["sharp"] for f in faces), default=0.0) or 1.0
        cands = [f for f in faces if f["activity"] > 0.012 and f["score"] >= 0.7] if speaking(s["t"]) else []
        # weight = mouth movement (capped: head turns cause spikes, real speech is steady) x focus
        #          x facing the camera x detection confidence
        weight = lambda f: (min(f["activity"], 0.03) * (f["sharp"] / top_sharp) ** 0.5
                            * f.get("frontal", 0.7) ** 2 * max(0.05, (f["score"] - 0.6) / 0.4))
        best = max(cands, key=weight, default=None)
        if best is not None and best["sharp"] < 0.35 * top_sharp:
            best = None  # the most "active" face is out of focus: not trustworthy
        raw.append(None if best is None else (best["cx"], best["cy"], weight(best)))
    for i, s in enumerate(samples):
        votes: dict[int, list] = {}
        for j in range(max(0, i - win), min(len(samples), i + win + 1)):
            if shot[j] != shot[i] or raw[j] is None:
                continue
            key = int(raw[j][0] * 6)  # ~1/6-frame-wide position bins = "which person"
            votes.setdefault(key, []).append(raw[j])
        if not votes:
            s["speaker"] = None
            continue
        best = max(votes.values(), key=lambda v: sum(x[2] for x in v))
        s["speaker"] = (float(np.median([x[0] for x in best])), float(np.median([x[1] for x in best])))
