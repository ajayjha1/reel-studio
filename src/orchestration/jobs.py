"""Background job runner. One render at a time (renders are CPU-bound); state lives in project.json,
so any process (dashboard, CLI) can observe progress."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

from core import log

logger = log.get("jobs")

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reelstudio-job")
_jobs: dict[str, Future] = {}


def submit(key: str, fn: Callable, *args) -> Future:
    if key in _jobs and not _jobs[key].done():
        raise RuntimeError(f"A job is already running for {key}")

    def wrapped():
        try:
            return fn(*args)
        except Exception as e:  # already recorded on the project by the pipeline
            logger.error("job %s failed: %s", key, e)
    _jobs[key] = _pool.submit(wrapped)
    return _jobs[key]


def running(key: str) -> bool:
    return key in _jobs and not _jobs[key].done()


def busy() -> bool:
    return any(not f.done() for f in _jobs.values())
