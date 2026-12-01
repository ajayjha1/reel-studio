"""Settings, styles and portable paths. Root = REELSTUDIO_ROOT env or the repo root."""
from __future__ import annotations

import os
import platform
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("REELSTUDIO_ROOT") or Path(__file__).resolve().parents[2])
IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"


@lru_cache
def settings() -> dict:
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))


@lru_cache
def _styles_file() -> dict:
    return yaml.safe_load((ROOT / "config" / "styles.yaml").read_text(encoding="utf-8"))


def styles() -> dict:
    return _styles_file()["styles"]


def style(name: str) -> dict:
    s = styles()
    if name not in s:
        raise ValueError(f"Unknown style '{name}'. Available: {', '.join(s)}")
    return {"name": name, **s[name]}


def caption_preset(name: str) -> dict:
    return _styles_file()["caption_presets"][name]


def path(key: str) -> Path:
    """Project directory by settings key (raw_footage, analysis, drafts, ...). Created on demand."""
    p = ROOT / settings()["paths"][key]
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolution(aspect: str, scale: float = 1.0) -> tuple[int, int]:
    w, h = settings()["aspect_ratios"][aspect]
    even = lambda v: max(2, int(round(v * scale / 2)) * 2)
    return even(w), even(h)


def rel(p: Path | str) -> str:
    """Store paths relative to ROOT (portable between machines) when possible."""
    p = Path(p).resolve()
    try:
        return p.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(p)


def resolve(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else ROOT / q
