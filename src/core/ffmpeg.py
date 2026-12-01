"""Portable ffmpeg/ffprobe discovery and execution with progress reporting."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Callable

from core import log
from core.config import IS_WINDOWS, settings

logger = log.get("ffmpeg")

_CANDIDATE_DIRS = (
    ["C:/ffmpeg/bin", os.path.expandvars("%LOCALAPPDATA%/Microsoft/WinGet/Links"),
     os.path.expandvars("%USERPROFILE%/scoop/shims"), "C:/ProgramData/chocolatey/bin"]
    if IS_WINDOWS else ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]
)


class FFmpegError(RuntimeError):
    pass


@lru_cache
def binary(name: str) -> str:
    """Locate ffmpeg/ffprobe: settings -> env (FFMPEG_PATH/FFPROBE_PATH) -> PATH -> common dirs."""
    configured = settings()["ffmpeg"].get(name, "auto")
    if configured and configured != "auto":
        return configured
    env = os.environ.get(f"{name.upper()}_PATH")
    if env:
        return env
    found = shutil.which(name)
    if found:
        return found
    exe = name + (".exe" if IS_WINDOWS else "")
    for d in _CANDIDATE_DIRS:
        if (Path(d) / exe).exists():
            return str(Path(d) / exe)
    raise FFmpegError(
        f"{name} not found. Install FFmpeg (macOS: `brew install ffmpeg`, Windows: `winget install Gyan.FFmpeg`) "
        f"or set {name.upper()}_PATH."
    )


def probe(file: Path | str) -> dict:
    out = subprocess.run(
        [binary("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(file)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise FFmpegError(f"ffprobe failed for {file}: {out.stderr.strip()}")
    return json.loads(out.stdout)


def run(args: list[str], duration: float | None = None, progress: Callable[[float], None] | None = None,
        desc: str = "ffmpeg") -> str:
    """Run ffmpeg. If duration+progress given, progress(0..1) is called as encoding advances.
    Returns stderr text (useful for filters that log, e.g. silencedetect/loudnorm)."""
    cmd = [binary("ffmpeg"), "-hide_banner", "-nostdin", "-y"]
    threads = settings()["ffmpeg"].get("threads", 0)
    if threads:
        cmd += ["-threads", str(threads)]
    cmd += args
    if progress and duration:
        cmd[1:1] = ["-progress", "pipe:1", "-nostats"]
    logger.debug("%s: %s", desc, " ".join(map(str, cmd)))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace")
    stderr_chunks: list[str] = []
    # Drain stderr on a thread so a chatty ffmpeg never blocks on a full pipe.
    import threading
    t = threading.Thread(target=lambda: stderr_chunks.append(proc.stderr.read()), daemon=True)
    t.start()
    if proc.stdout:
        for line in proc.stdout:
            if progress and duration and line.startswith("out_time_us="):
                try:
                    progress(min(1.0, int(line.split("=")[1]) / 1e6 / duration))
                except ValueError:
                    pass
    proc.wait()
    t.join()
    err = "".join(stderr_chunks)
    if proc.returncode != 0:
        tail = "\n".join(err.strip().splitlines()[-15:])
        raise FFmpegError(f"{desc} failed (exit {proc.returncode}):\n{tail}")
    if progress:
        progress(1.0)
    return err


def has_encoder(name: str) -> bool:
    out = subprocess.run([binary("ffmpeg"), "-hide_banner", "-encoders"], capture_output=True, text=True)
    return f" {name} " in out.stdout
