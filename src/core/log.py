import logging
from logging.handlers import RotatingFileHandler

from core.config import path

_configured = False


def get(name: str) -> logging.Logger:
    global _configured
    if not _configured:
        root = logging.getLogger("reelstudio")
        root.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        fh = RotatingFileHandler(path("logs") / "reelstudio.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(fh)
        root.addHandler(sh)
        _configured = True
    return logging.getLogger(f"reelstudio.{name}")
