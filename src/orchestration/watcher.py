"""Watch Media/RawFootage and analyze new footage in the background.
Status is written to Analysis/_watcher.json so the dashboard can display it."""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from analysis.analyze import analysis_path, analyze_file
from core import log
from core.config import path, rel, settings
from ingestion.discover import find_videos, is_video

logger = log.get("watcher")
STATUS = lambda: path("analysis") / "_watcher.json"


def _write_status(state: dict) -> None:
    state["ts"] = time.time()
    tmp = STATUS().with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATUS())


def read_status() -> dict:
    try:
        st = json.loads(STATUS().read_text())
        if time.time() - st.get("ts", 0) > 15:  # watcher heartbeat stops if it was killed
            st["running"] = False
        return st
    except (FileNotFoundError, json.JSONDecodeError):
        return {"running": False}


class _Handler(FileSystemEventHandler):
    def __init__(self, q: queue.Queue):
        self.q = q

    def on_created(self, event):
        if not event.is_directory and is_video(Path(event.src_path)):
            self.q.put(Path(event.src_path))

    def on_moved(self, event):
        if not event.is_directory and is_video(Path(event.dest_path)):
            self.q.put(Path(event.dest_path))


def _wait_stable(p: Path, seconds: float) -> bool:
    """Wait until the file stops growing (copy finished)."""
    last, stable_since = -1, time.time()
    while True:
        if not p.exists():
            return False
        size = p.stat().st_size
        if size != last:
            last, stable_since = size, time.time()
        elif time.time() - stable_since >= seconds:
            return True
        time.sleep(0.5)


def run_forever() -> None:
    folder = path("raw_footage")
    q: queue.Queue = queue.Queue()
    state = {"running": True, "folder": rel(folder), "queue": [], "current": None, "done": [], "errors": [],
             "updated": time.strftime("%H:%M:%S")}
    for f in find_videos():  # catch up on files added while we were not running
        try:
            if not analysis_path(f).exists():
                q.put(f)
        except OSError:
            pass
    obs = Observer()
    obs.schedule(_Handler(q), str(folder), recursive=True)
    obs.start()
    logger.info("Watching %s for new footage", folder)
    stable = settings()["watcher"]["stable_seconds"]
    try:
        while True:
            state["queue"] = [rel(p) for p in list(q.queue)]
            state["updated"] = time.strftime("%H:%M:%S")
            _write_status(state)
            try:
                f = q.get(timeout=2)
            except queue.Empty:
                continue
            if not _wait_stable(f, stable):
                continue
            state["current"] = {"file": rel(f), "progress": 0.0, "step": "starting"}
            try:
                def prog(v, m):
                    state["current"] = {"file": rel(f), "progress": round(v, 2), "step": m}
                    _write_status(state)
                analyze_file(f, progress=prog)
                state["done"] = (state["done"] + [rel(f)])[-50:]
            except Exception as e:
                logger.exception("Auto-analysis failed for %s", f)
                state["errors"] = (state["errors"] + [f"{rel(f)}: {e}"])[-20:]
            state["current"] = None
    except KeyboardInterrupt:
        pass
    finally:
        obs.stop()
        obs.join()
        state["running"] = False
        _write_status(state)


def start_background() -> threading.Thread:
    t = threading.Thread(target=run_forever, daemon=True, name="reelstudio-watcher")
    t.start()
    return t
