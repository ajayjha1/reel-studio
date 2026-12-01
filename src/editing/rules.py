"""Offline fallback for editing instructions: keyword rules -> planner overrides.
Used when no AI backend is available (or AI fails). Covers the most common revision requests."""
from __future__ import annotations

import re

from core.config import style as load_style


def parse(instruction: str, style_name: str, current: dict | None = None) -> tuple[dict, dict, list[str]]:
    """Returns (style_overrides, plan_args, understood). plan_args may contain duration/music/title/seed_inc."""
    t = instruction.lower()
    st = load_style(style_name)
    ov: dict = {}
    args: dict = {}
    done: list[str] = []

    def pace(f: float, label: str):
        ov["clip"] = {"min": round(st["clip"]["min"] * f, 2), "max": round(st["clip"]["max"] * f, 2)}
        if "beats_per_cut" in st:
            ov["beats_per_cut"] = max(1, round(st["beats_per_cut"] * f))
        if "max_pause" in st:
            ov["max_pause"] = round(st["max_pause"] * f, 2)
        done.append(label)

    if re.search(r"faster|quicker|more energy|punchier|snappier|speed (it )?up", t):
        pace(0.6, "faster pacing")
    elif re.search(r"slower|calmer|breathe|less hectic|slow (it )?down", t):
        pace(1.5, "slower pacing")
    m = re.search(r"(\d{1,3})\s*(s\b|sec|second)", t)
    if m:
        args["duration"] = float(m.group(1))
        done.append(f"duration {m.group(1)}s")
    if re.search(r"(no|remove|without|disable|turn off|hide)\s+(the\s+)?(captions|subtitles)|captions off", t):
        ov["captions"] = {"enabled": False}
        done.append("captions off")
    elif re.search(r"(add|enable|show|turn on)\s+(the\s+)?(captions|subtitles)|captions on", t):
        ov["captions"] = {"enabled": True}
        done.append("captions on")
    if re.search(r"(no|remove|without)\s+(the\s+)?music", t):
        args["music"] = "none"
        done.append("music removed")
    if re.search(r"no transitions|hard cuts|only cuts|just cuts", t):
        ov["transitions"] = {"probability": 0.0}
        done.append("hard cuts only")
    elif re.search(r"more transitions", t):
        ov["transitions"] = {"probability": 0.85}
        done.append("more transitions")
    if re.search(r"no zoom|remove zoom|without zoom", t):
        ov["zoom"] = {"type": "none"}
        done.append("zoom off")
    elif re.search(r"more zoom", t):
        ov["zoom"] = {"probability": 0.9}
        done.append("more zoom")
    if re.search(r"no slow[ -]?mo|no slow motion", t):
        ov["speed"] = {"slowmo_probability": 0.0, "ramp_probability": 0.0}
        done.append("slow motion off")
    elif re.search(r"more slow[ -]?mo|more slow motion|speed ramps?", t):
        ov["speed"] = {"slowmo_probability": 0.6, "ramp_probability": 0.5}
        done.append("more slow motion / ramps")
    tones = {"warmer|warm": "warm", "cooler|cold|cool": "cool", "black and white|b&w|monochrome|mono": "mono",
             "vivid|more colou?r|saturated": "vivid", "faded|vintage|film look": "faded",
             "teal|orange|cinematic look": "teal_orange", "natural|neutral|no grade": "neutral"}
    for pat, tone in tones.items():
        if re.search(pat, t):
            ov.setdefault("grade", {})["tone"] = tone
            done.append(f"{tone} grade")
            break
    g = st["grade"]
    if "more contrast" in t:
        ov.setdefault("grade", {})["contrast"] = round(g["contrast"] + 0.1, 2)
        done.append("more contrast")
    if re.search(r"brighter", t):
        ov.setdefault("grade", {})["brightness"] = round(g["brightness"] + 0.05, 2)
        done.append("brighter")
    elif re.search(r"darker|moodier", t):
        ov.setdefault("grade", {})["brightness"] = round(g["brightness"] - 0.05, 2)
        done.append("darker")
    if re.search(r"blur(red)? background|whole frame|don'?t crop|no crop|letterbox", t):
        ov["reframe"] = "blur_fill"
        done.append("blurred-background reframe")
    if re.search(r"different (clips|shots|moments)|other shots|shuffle|try again|new version", t):
        args["seed_inc"] = 1
        done.append("new clip selection")
    m = re.search(r"title[:\s]+[\"“']?([^\"”']{2,60})[\"”']?", instruction, re.I)
    if m and not re.search(r"(no|remove)\s+title", t):
        args["title"] = m.group(1).strip()
        done.append(f"title '{args['title']}'")
    return ov, args, done
