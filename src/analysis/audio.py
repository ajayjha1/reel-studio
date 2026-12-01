"""Audio analysis: silence detection (ffmpeg), loudness envelope, music beats/tempo/drop (librosa)."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

from core import ffmpeg, log
from core.config import path, rel, settings

logger = log.get("analysis.audio")

ENERGY_HOP = 0.1  # seconds per loudness-envelope value


def decode_mono(file: Path, sr: int = 16000) -> np.ndarray:
    cmd = [ffmpeg.binary("ffmpeg"), "-v", "error", "-nostdin", "-i", str(file), "-vn", "-ac", "1",
           "-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True)
    if out.returncode != 0:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(out.stdout, np.float32)


def energy_envelope(file: Path) -> list[float]:
    """RMS per ENERGY_HOP seconds, in dBFS clipped to [-60, 0] then scaled 0..1."""
    sr = 16000
    y = decode_mono(file, sr)
    hop = int(sr * ENERGY_HOP)
    if len(y) < hop:
        return []
    frames = y[: len(y) // hop * hop].reshape(-1, hop)
    db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-9)
    return [round(float(v), 3) for v in (np.clip(db, -60, 0) + 60) / 60]


def silences(file: Path, duration: float) -> list[dict]:
    cfg = settings()["analysis"]
    err = ffmpeg.run(["-i", str(file), "-vn", "-af",
                      f"silencedetect=noise={cfg['silence_db']}dB:d={cfg['silence_min']}", "-f", "null", "-"],
                     desc="silencedetect")
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        out.append({"start": round(max(0.0, s), 3), "end": round(e, 3), "duration": round(e - max(0.0, s), 3)})
    return out


def music_analysis(file: Path) -> dict:
    """Tempo, beat grid, downbeats and the 'drop' (largest sustained energy rise). Cached in Analysis/music."""
    from ingestion.discover import fingerprint

    cache = path("analysis") / "music" / f"{file.stem}_{fingerprint(file)}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    import librosa  # heavy import, keep lazy

    y, sr = librosa.load(str(file), sr=22050, mono=True)
    duration = len(y) / sr
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr, units="frames")
    beats = librosa.frames_to_time(beat_frames, sr=sr).tolist()
    onset = librosa.onset.onset_strength(y=y, sr=sr)
    rms = librosa.feature.rms(y=y)[0]
    times = librosa.times_like(rms, sr=sr)
    # Drop = point with the largest increase between the mean energy of the 4s before and after.
    w = max(1, int(4 / (times[1] - times[0]))) if len(times) > 1 else 1
    drop = 0.0
    if len(rms) > 2 * w:
        c = np.cumsum(np.insert(rms, 0, 0))
        idx = np.arange(w, len(rms) - w)
        rise = (c[idx + w] - c[idx]) / w - (c[idx] - c[idx - w]) / w
        drop = float(times[idx[int(np.argmax(rise))]])
        if beats:  # snap to nearest beat
            drop = min(beats, key=lambda b: abs(b - drop))
    # Downbeat guess: the beat phase (0..3) with the strongest average onset.
    phase = 0
    if len(beat_frames) >= 8:
        strengths = [onset[beat_frames[p::4].clip(0, len(onset) - 1)].mean() for p in range(4)]
        phase = int(np.argmax(strengths))
    result = {
        "file": rel(file), "duration": round(duration, 3),
        "tempo": round(float(np.atleast_1d(tempo)[0]), 2),
        "beats": [round(b, 3) for b in beats],
        "downbeats": [round(b, 3) for b in beats[phase::4]],
        "drop": round(drop, 3),
        "energy": [round(float(v), 4) for v in (rms / (rms.max() + 1e-9))[:: max(1, len(rms) // 400)]],
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(result))
    return result
