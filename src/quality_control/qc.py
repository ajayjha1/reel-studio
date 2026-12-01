"""Automated checks on a rendered file: format, duration, loudness, black frames, silence."""
from __future__ import annotations

import re
from pathlib import Path

from core import ffmpeg
from core.config import resolution, settings


def check(video: Path, tl: dict, quality: str = "draft") -> dict:
    issues, warnings = [], []
    info = ffmpeg.probe(video)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    W, H = resolution(tl["aspect"], settings()["render"][quality]["scale"])
    dur = float(info["format"]["duration"])
    if not v:
        issues.append("no video stream")
    elif (int(v["width"]), int(v["height"])) != (W, H):
        issues.append(f"resolution {v['width']}x{v['height']} != expected {W}x{H}")
    if not a:
        issues.append("no audio stream")
    if abs(dur - tl["duration"]) > 0.25:
        issues.append(f"duration {dur:.2f}s differs from timeline {tl['duration']:.2f}s")
    if dur > 90:
        warnings.append(f"{dur:.0f}s is longer than Instagram's 90s Reel limit for many accounts")

    err = ffmpeg.run(["-i", str(video), "-vf", "blackdetect=d=0.5:pix_th=0.08", "-af", "ebur128=framelog=quiet",
                      "-f", "null", "-"], desc="qc analysis")
    blacks = [(float(s), float(e)) for s, e in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    loud = float(lufs[-1]) if lufs else None
    target = settings()["render"]["loudness"]["I"]
    if loud is None:
        warnings.append("could not measure loudness")
    elif loud < -40:
        warnings.append(f"audio is near-silent ({loud:.1f} LUFS)")
    elif abs(loud - target) > 3:
        warnings.append(f"integrated loudness {loud:.1f} LUFS (target {target})")
    if blacks:
        warnings.append("black frames at " + ", ".join(f"{s:.1f}-{e:.1f}s" for s, e in blacks))
    return {"passed": not issues, "issues": issues, "warnings": warnings, "duration": round(dur, 3),
            "loudness_lufs": loud, "resolution": f"{v['width']}x{v['height']}" if v else None,
            "size_mb": round(video.stat().st_size / 1e6, 2)}
