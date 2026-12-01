"""Animated captions + titles rendered with Pillow into a transparent overlay track.

Works with ANY ffmpeg build (no libass/drawtext needed). Each distinct visual state is drawn once
to a PNG; an ffconcat list with per-state durations becomes the overlay video stream.
Animations: pop (scale in), fade, slide; karaoke highlight of the active word.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.config import IS_MAC, IS_WINDOWS, caption_preset, path

INTRO_FRAMES = 4
POP_SCALES = [0.72, 0.9, 1.06, 1.0]

_ALIASES = {  # Windows short file names for common fonts
    "arialblack": ["ariblk"], "arialbold": ["arialbd"], "arial": ["arial"], "impact": ["impact"],
    "georgia": ["georgia"], "timesnewroman": ["times"], "helveticaneue": ["helveticaneue"],
}


def _font_dirs() -> list[Path]:
    dirs = [path("assets") / "fonts"]
    if IS_MAC:
        dirs += [Path("/System/Library/Fonts/Supplemental"), Path("/System/Library/Fonts"),
                 Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    elif IS_WINDOWS:
        dirs += [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
    else:
        dirs += [Path("/usr/share/fonts"), Path.home() / ".fonts"]
    return [d for d in dirs if d.exists()]


@lru_cache
def _font_files() -> dict[str, Path]:
    files = {}
    for d in _font_dirs():
        for f in d.rglob("*"):
            if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                files.setdefault(f.stem.lower().replace(" ", "").replace("-", ""), f)
    return files


@lru_cache
def find_font(names: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    files = _font_files()
    for n in names:
        key = n.lower().replace(" ", "").replace("-", "")
        for k in [key] + _ALIASES.get(key, []):
            if k in files:
                return ImageFont.truetype(str(files[k]), size)
    for k in ("dejavusansbold", "arialbd", "arial", "helvetica"):
        if k in files:
            return ImageFont.truetype(str(files[k]), size)
    return ImageFont.load_default(size=size)


def _hex(c: str | None, alpha: int = 255) -> tuple[int, int, int, int]:
    c = (c or "#FFFFFF").lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha


def _wrap(words: list[str], font, max_w: float, space: float) -> list[list[int]]:
    lines, cur, cur_w = [], [], 0.0
    for i, w in enumerate(words):
        ww = font.getlength(w)
        if cur and cur_w + space + ww > max_w:
            lines.append(cur)
            cur, cur_w = [], 0.0
        cur_w += (space if cur else 0) + ww
        cur.append(i)
    if cur:
        lines.append(cur)
    return lines


def render_block(text_words: list[str], preset: dict, W: int, H: int, active: int | None) -> Image.Image:
    """Draw a caption/title block (tight RGBA image). `active` = index of highlighted word."""
    size = max(12, int(preset["size"] * H))
    font = find_font(tuple(preset["font"]), size)
    words = [w.upper() if preset.get("upper") else w for w in text_words]
    tracking = preset.get("tracking", 0) * size
    space = font.getlength(" ") + tracking
    stroke = int(preset.get("stroke", 0) * H / 1920 + 0.5) if preset.get("stroke") else 0
    lines = _wrap(words, font, W * 0.86, space)
    if len(lines) > 1:  # balance: narrowest width that keeps the same line count (avoids 1-word orphans)
        width = W * 0.86
        while width > W * 0.3:
            trial = _wrap(words, font, width * 0.96, space)
            if len(trial) != len(lines):
                break
            lines, width = trial, width * 0.96
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * 1.12)
    widths = [sum(font.getlength(words[i]) + len(words[i]) * tracking for i in ln) + space * (len(ln) - 1) for ln in lines]
    pad = stroke + int(size * (0.35 if preset.get("box") else 0.1))
    bw, bh = int(max(widths) + 2 * pad), int(lh * len(lines) + 2 * pad)
    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if preset.get("box"):
        d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=int(size * 0.35), fill=(0, 0, 0, 150))
    color, hl, sc = _hex(preset["color"]), preset.get("highlight"), _hex(preset.get("stroke_color"))
    for li, ln in enumerate(lines):
        x = (bw - widths[li]) / 2
        y = pad + li * lh
        for i in ln:
            fill = _hex(hl) if (hl and active == i) else color
            if tracking:
                for ch in words[i]:
                    d.text((x, y), ch, font=font, fill=fill, stroke_width=stroke, stroke_fill=sc)
                    x += font.getlength(ch) + tracking
                x += space - tracking
            else:
                d.text((x, y), words[i], font=font, fill=fill, stroke_width=stroke, stroke_fill=sc)
                x += font.getlength(words[i]) + space
    return img


def _elements(tl: dict) -> list[dict]:
    els = []
    cap = tl.get("captions", {})
    if cap.get("enabled"):
        preset = caption_preset(cap.get("preset", "bold"))
        for it in cap.get("items", []):
            els.append({"start": it["start"], "end": it["end"], "words": it["text"].split(),
                        "word_times": [w["start"] for w in it.get("words", [])], "preset": preset,
                        "position": preset["position"]})
    for ti in tl.get("titles", []):
        preset = caption_preset(ti.get("preset", "bold"))
        els.append({"start": ti["start"], "end": ti["end"], "words": ti["text"].split(), "word_times": [],
                    "preset": {**preset, "highlight": None}, "position": ti.get("position", preset["position"])})
    return els


def build_overlay(tl: dict, W: int, H: int, out_dir: Path) -> Path | None:
    """Render overlay states; returns an ffconcat file path, or None when there is nothing to draw."""
    els = _elements(tl)
    if not els:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = tl["fps"]
    total = tl["duration"]
    times = {0.0, total}
    for e in els:
        times |= {e["start"], e["end"], *e["word_times"]}
        times |= {e["start"] + k / fps for k in range(1, INTRO_FRAMES)}
    times = sorted(t for t in times if 0 <= t <= total)
    cache: dict[tuple, str] = {}
    entries = []
    for a, b in zip(times, times[1:]):
        if b - a < 1e-4:
            continue
        state = []
        for ei, e in enumerate(els):
            if e["start"] <= a < e["end"]:
                k = int(round((a - e["start"]) * fps))
                active = None
                if e["word_times"]:
                    active = max([i for i, wt in enumerate(e["word_times"]) if wt <= a + 1e-4], default=0)
                state.append((ei, min(k, INTRO_FRAMES - 1), active))
        key = tuple(state)
        if key not in cache:
            cache[key] = _draw_state(els, key, W, H, out_dir / f"s{len(cache):05d}.png")
        entries.append((cache[key], b - a))
    lst = out_dir / "overlay.ffconcat"
    with open(lst, "w", encoding="utf-8") as fh:
        fh.write("ffconcat version 1.0\n")
        for f, d in entries:
            fh.write(f"file '{Path(f).name}'\nduration {d:.4f}\n")
        fh.write(f"file '{Path(entries[-1][0]).name}'\n")  # concat demuxer needs the last file repeated
    return lst


def _draw_state(els: list[dict], state: tuple, W: int, H: int, out: Path) -> str:
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for ei, k, active in state:
        e = els[ei]
        block = render_block(e["words"], e["preset"], W, H, active)
        anim = e["preset"].get("animation", "fade")
        progress = (k + 1) / INTRO_FRAMES
        dy = 0
        if anim == "pop":
            s = POP_SCALES[k]
            block = block.resize((max(1, int(block.width * s)), max(1, int(block.height * s))), Image.LANCZOS)
        elif anim == "fade":
            alpha = block.getchannel("A").point(lambda v: int(v * progress))
            block.putalpha(alpha)
        elif anim == "slide":
            dy = int((1 - progress) * H * 0.02)
            block.putalpha(block.getchannel("A").point(lambda v: int(v * progress)))
        x = (W - block.width) // 2
        y = int(e["position"] * H - block.height / 2) + dy
        frame.alpha_composite(block, (max(0, x), max(0, min(H - block.height, y))))
    frame.save(out, compress_level=1)
    return str(out)
