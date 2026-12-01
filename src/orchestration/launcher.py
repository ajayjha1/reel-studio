"""`reelstudio start`: check environment, sync skills, run folder watcher + Streamlit dashboard."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from core import ffmpeg, log
from core.config import ROOT, path, settings

logger = log.get("launcher")


def preflight() -> None:
    for key in settings()["paths"]:
        path(key)  # creates missing folders
    for sub in ("fonts", "overlays", "transitions", "music", "sfx", "luts"):
        (path("assets") / sub).mkdir(exist_ok=True)
    ffmpeg.binary("ffmpeg")
    ffmpeg.binary("ffprobe")
    sync_skills()


def sync_skills() -> None:
    """Mirror Skills/* into .claude/skills/ so Claude Code discovers them (copy: works on Windows too)."""
    src, dst = ROOT / "Skills", ROOT / ".claude" / "skills"
    if not src.exists():
        return
    for d in src.iterdir():
        f = d / "SKILL.md"
        if f.exists():
            target = dst / d.name / "SKILL.md"
            if not target.exists() or target.read_bytes() != f.read_bytes():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, target)


def _open_when_ready(url: str) -> None:
    if os.environ.get("BROWSER") == "none":
        return
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/_stcore/health", timeout=1)
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(1)


def launch(with_watcher: bool = True) -> None:
    preflight()
    procs = []
    if with_watcher and settings()["watcher"].get("auto_analyze", True):
        procs.append(subprocess.Popen([sys.executable, "-m", "orchestration.cli", "watch"], cwd=ROOT))
    app = ROOT / "src" / "interface" / "dashboard.py"
    url = "http://localhost:8501"
    print(f"\n  ReelStudio dashboard: {url}   (Ctrl+C to stop)\n")
    threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    try:
        # headless avoids Streamlit's interactive first-run prompt; we open the browser ourselves
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(app), "--server.headless", "true",
                        "--browser.gatherUsageStats", "false", "--server.maxUploadSize", "4096"], cwd=ROOT)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
