"""Find footage/music, import new files (never overwriting), and extract metadata."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from core import ffmpeg, log
from core.config import path, rel, settings

logger = log.get("ingestion")


def _exts(kind: str) -> set[str]:
    return {e.lower() for e in settings()[f"{kind}_extensions"]}


def is_video(p: Path) -> bool:
    return p.suffix.lower() in _exts("video") and not p.name.startswith(".")


def is_audio(p: Path) -> bool:
    return p.suffix.lower() in _exts("audio") and not p.name.startswith(".")


def find_videos(folder: Path | None = None) -> list[Path]:
    folder = folder or path("raw_footage")
    return sorted(p for p in folder.rglob("*") if p.is_file() and is_video(p))


def find_music() -> list[Path]:
    out = []
    for folder in (path("audio"), path("assets") / "music"):
        out += [p for p in folder.rglob("*") if p.is_file() and is_audio(p)]
    return sorted(out)


def import_files(files: list[Path], dest: Path | None = None) -> list[Path]:
    """Copy files into RawFootage (or dest). Existing files are never overwritten: a suffix is added."""
    dest = dest or path("raw_footage")
    imported = []
    for f in files:
        f = Path(f)
        target = dest / f.name
        n = 1
        while target.exists():
            if target.stat().st_size == f.stat().st_size and fingerprint(target) == fingerprint(f):
                logger.info("Skip import, identical file already present: %s", target.name)
                break
            target = dest / f"{f.stem}_{n}{f.suffix}"
            n += 1
        else:
            shutil.copy2(f, target)
            logger.info("Imported %s -> %s", f, rel(target))
        imported.append(target)
    return imported


def fingerprint(p: Path) -> str:
    """Cheap content id: size + mtime-independent hash of first/last 1 MB."""
    h = hashlib.sha1(str(p.stat().st_size).encode())
    with open(p, "rb") as fh:
        h.update(fh.read(1 << 20))
        if p.stat().st_size > 2 << 20:
            fh.seek(-(1 << 20), 2)
            h.update(fh.read())
    return h.hexdigest()[:12]


def _fps(rate: str) -> float:
    try:
        n, d = rate.split("/")
        return round(float(n) / float(d), 3) if float(d) else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def metadata(p: Path) -> dict:
    info = ffmpeg.probe(p)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if v is None:
        raise ValueError(f"No video stream in {p}")
    w, h = int(v["width"]), int(v["height"])
    rotation = 0
    for sd in v.get("side_data_list", []):
        rotation = int(sd.get("rotation", rotation) or 0)
    rotation = int(v.get("tags", {}).get("rotate", rotation))
    if abs(rotation) % 180 == 90:  # ffmpeg auto-rotates on decode, so report display size
        w, h = h, w
    duration = float(info["format"].get("duration") or v.get("duration") or 0)
    return {
        "file": rel(p),
        "name": p.name,
        "size_bytes": p.stat().st_size,
        "duration": round(duration, 3),
        "width": w,
        "height": h,
        "aspect": round(w / h, 4) if h else 0,
        "orientation": "vertical" if h > w else "horizontal" if w > h else "square",
        "fps": _fps(v.get("avg_frame_rate") or v.get("r_frame_rate", "0/1")),
        "video_codec": v.get("codec_name"),
        "rotation": rotation,
        "has_audio": a is not None,
        "audio_codec": a.get("codec_name") if a else None,
        "sample_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None,
        "created": info["format"].get("tags", {}).get("creation_time"),
    }
