"""Editing timeline (JSON) — schema, validation and normalization.

A timeline is self-contained: the renderer needs nothing else. Shape:
{
  "version": 1, "project": str, "style": str, "aspect": "9:16", "fps": 30, "duration": float,
  "clips": [{
      "id": int, "source": "RawFootage/a.mp4",
      "src_in": float,             # seconds into source
      "length": float,             # seconds this clip owns on the output timeline
      "speed": float,              # 0.25..4 (0.5 = slow motion)
      "transition": {"type": "cut"|<xfade name>, "duration": float},   # into the NEXT clip
      "zoom": {"type": "none"|"slow_in"|"slow_out"|"punch", "amount": float},
      "reframe": {"mode": "crop"|"blur_fill"|"fit", "fx": 0..1, "fy": 0..1},
      "reason": str,
      # derived by normalize(): start, render_duration, src_out
  }],
  "music": {"path": str, "start": float, "volume": float, "duck": bool, "tempo": float, "drop": float|None} | null,
  "source_audio": float,
  "grade": {...ffmpeg grade params...},
  "captions": {"enabled": bool, "preset": str, "items": [{"start","end","text","words":[{"start","end","text"}]}]},
  "titles": [{"start","end","text","preset","position"}],
  "sfx": [{"time","type","volume","manual"?}],
  "sfx_settings": {...}, "notes": [str]
}
"""
from __future__ import annotations

import copy
import re

from core.config import caption_preset, resolve

XFADE = {
    "fade", "wipeleft", "wiperight", "wipeup", "wipedown", "slideleft", "slideright", "slideup", "slidedown",
    "circlecrop", "rectcrop", "distance", "fadeblack", "fadewhite", "radial", "smoothleft", "smoothright",
    "smoothup", "smoothdown", "circleopen", "circleclose", "vertopen", "vertclose", "horzopen", "horzclose",
    "dissolve", "pixelize", "diagtl", "diagtr", "diagbl", "diagbr", "hlslice", "hrslice", "vuslice", "vdslice",
    "hblur", "fadegrays", "wipetl", "wipetr", "wipebl", "wipebr", "squeezeh", "squeezev", "zoomin",
}
ZOOMS = {"none", "slow_in", "slow_out", "punch"}
REFRAMES = {"crop", "blur_fill", "fit"}


def _sources(timeline: dict) -> dict[str, dict]:
    """source path -> analysis (loaded lazily, cached per call)."""
    from analysis.analyze import load
    out = {}
    for c in timeline["clips"]:
        if c["source"] not in out:
            a = load(c["source"])
            if a is None:
                raise ValueError(f"No analysis for {c['source']}; run analysis first")
            out[c["source"]] = a
    return out


def normalize(timeline: dict) -> dict:
    """Recompute every derived field (start times, overlaps, source spans, captions, auto SFX).
    Safe to call after any edit (human or AI): it clamps values into valid ranges."""
    tl = copy.deepcopy(timeline)
    fps = tl.get("fps", 30)
    q = lambda x: round(round(float(x) * fps) / fps, 4)
    analyses = _sources(tl)
    clips = [c for c in tl["clips"] if float(c.get("length", 0)) * fps >= 3]  # drop clips < 3 frames
    t = 0.0
    for i, c in enumerate(clips):
        meta = analyses[c["source"]]["metadata"]
        c["id"] = i
        c["speed"] = min(4.0, max(0.25, float(c.get("speed", 1.0))))
        c["length"] = q(c["length"])
        c.setdefault("zoom", {"type": "none", "amount": 0.0})
        if c["zoom"].get("type") not in ZOOMS:
            c["zoom"] = {"type": "none", "amount": 0.0}
        c["zoom"]["amount"] = min(0.5, max(0.0, float(c["zoom"].get("amount", 0.0))))
        r = c.setdefault("reframe", {"mode": "crop", "fx": 0.5, "fy": 0.45})
        r["mode"] = r.get("mode") if r.get("mode") in REFRAMES else "crop"
        r.setdefault("auto", True)
        r["fx"] = min(1.0, max(0.0, float(r.get("fx", 0.5))))
        r["fy"] = min(1.0, max(0.0, float(r.get("fy", 0.45))))
        tr = c.get("transition") or {}
        ttype = tr.get("type", "cut")
        if ttype not in XFADE or i == len(clips) - 1:
            ttype = "cut"
        nxt = clips[i + 1]["length"] if i + 1 < len(clips) else 0
        td = q(min(float(tr.get("duration", 0.0)), 0.4 * c["length"], 0.4 * nxt)) if ttype != "cut" else 0.0
        if td < 2 / fps:
            ttype, td = "cut", 0.0
        c["transition"] = {"type": ttype, "duration": td}
        c["render_duration"] = round(c["length"] + td, 4)
        src_dur = float(meta["duration"])
        span = c["render_duration"] * c["speed"]
        if span > src_dur - 0.05:  # footage too short for the slot: slow it down to fit
            c["speed"] = max(0.25, (src_dur - 0.05) / c["render_duration"])
            span = c["render_duration"] * c["speed"]
        c["src_in"] = round(min(max(0.0, float(c.get("src_in", 0.0))), max(0.0, src_dur - span - 0.05)), 3)
        c["src_out"] = round(c["src_in"] + span, 3)
        if r["auto"]:  # follow the subject inside exactly this source range
            f = focus_for(analyses[c["source"]], c["src_in"], c["src_out"])
            if f:
                r["fx"], r["fy"] = f
        c["start"] = round(t, 4)
        t += c["length"]
    tl["clips"] = clips
    tl["duration"] = round(t, 4)

    cap = tl.setdefault("captions", {"enabled": False, "preset": "bold"})
    if cap.get("enabled") and not cap.get("manual"):
        cap["items"] = build_captions(tl, analyses, caption_preset(cap.get("preset", "bold")))
    elif not cap.get("enabled"):
        cap["items"] = []
    for ti in tl.setdefault("titles", []):
        ti["start"] = max(0.0, min(float(ti["start"]), tl["duration"]))
        ti["end"] = max(ti["start"] + 0.2, min(float(ti["end"]), tl["duration"]))
    tl["sfx"] = [s for s in tl.get("sfx", []) if s.get("manual")] + auto_sfx(tl)
    return tl


def focus_for(a: dict, s: float, e: float) -> tuple[float, float] | None:
    """Median subject position in [s, e]: active speaker if found in >=20% of samples, else faces
    (>=25%), else motion centroid, else None."""
    track = [p for p in a.get("focus_track", []) if s <= p[0] <= e]
    if not track:
        return None
    spk = [p for p in track if p[3] == 3]
    faces = [p for p in track if p[3] in (1, 3)]
    if len(spk) >= 0.2 * len(track):
        pick = spk
    elif len(faces) >= 0.25 * len(track):
        pick = faces
    else:
        pick = [p for p in track if p[3] in (1, 2, 3)]
    if not pick:
        return None
    xs, ys = sorted(p[1] for p in pick), sorted(p[2] for p in pick)
    return round(xs[len(xs) // 2], 3), round(ys[len(ys) // 2], 3)


_SENTENCE_END = re.compile(r"[.!?…]$")


def build_captions(tl: dict, analyses: dict, preset: dict) -> list[dict]:
    words = []
    for c in tl["clips"]:
        tr = analyses[c["source"]].get("transcript") or {}
        visible_end = c["src_in"] + c["length"] * c["speed"]
        for seg in tr.get("segments", []):
            if seg["end"] < c["src_in"] or seg["start"] > visible_end:
                continue
            for w in seg["words"]:
                mid = (w["start"] + w["end"]) / 2
                if c["src_in"] <= mid < visible_end:
                    s = c["start"] + (max(w["start"], c["src_in"]) - c["src_in"]) / c["speed"]
                    e = c["start"] + (min(w["end"], visible_end) - c["src_in"]) / c["speed"]
                    words.append({"start": round(s, 3), "end": round(max(e, s + 0.08), 3), "text": w["text"]})
    words.sort(key=lambda w: w["start"])
    items, chunk = [], []
    per = max(1, int(preset.get("words", 3)))
    for i, w in enumerate(words):
        chunk.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if len(chunk) >= per or nxt is None or nxt["start"] - w["end"] > 0.6 or _SENTENCE_END.search(w["text"]):
            items.append({"start": chunk[0]["start"], "end": chunk[-1]["end"],
                          "text": " ".join(x["text"] for x in chunk), "words": chunk})
            chunk = []
    for a, b in zip(items, items[1:]):  # hold each caption until the next one (max +0.4s)
        a["end"] = round(min(b["start"], a["end"] + 0.4), 3)
    if items:
        items[-1]["end"] = round(min(tl["duration"], items[-1]["end"] + 0.4), 3)
    return items


def auto_sfx(tl: dict) -> list[dict]:
    cfg = tl.get("sfx_settings") or {}
    vol = float(cfg.get("volume", 0.0))
    if vol <= 0:
        return []
    out = []
    if cfg.get("transition"):
        for c in tl["clips"][:-1]:
            if c["transition"]["type"] != "cut":
                out.append({"time": round(max(0.0, c["start"] + c["length"] - 0.12), 3),
                            "type": cfg["transition"], "volume": vol})
    m = tl.get("music")
    if cfg.get("impact_on_drop") and m and m.get("drop") is not None:
        d = m["drop"] - m["start"]
        if 0.5 < d < tl["duration"] - 0.5:
            out.append({"time": round(d, 3), "type": "impact", "volume": vol})
            if d > 2.0:
                out.append({"time": round(d - 1.6, 3), "type": "riser", "volume": vol * 0.7})
    return sorted(out, key=lambda s: s["time"])


def validate(tl: dict) -> list[str]:
    """Return a list of problems (empty = valid). Run on normalized timelines."""
    errs = []
    for key in ("style", "aspect", "fps", "clips"):
        if key not in tl:
            errs.append(f"missing '{key}'")
    if not tl.get("clips"):
        errs.append("timeline has no clips")
    for c in tl.get("clips", []):
        p = resolve(c["source"])
        if not p.exists():
            errs.append(f"clip {c.get('id')}: source not found {c['source']}")
        if c.get("length", 0) <= 0:
            errs.append(f"clip {c.get('id')}: non-positive length")
        if c.get("src_out", 0) <= c.get("src_in", 0):
            errs.append(f"clip {c.get('id')}: empty source range")
    m = tl.get("music")
    if m and not resolve(m["path"]).exists():
        errs.append(f"music not found: {m['path']}")
    for it in tl.get("captions", {}).get("items", []):
        if it["end"] <= it["start"]:
            errs.append(f"caption '{it['text']}' has end <= start")
    return errs


def summary(tl: dict) -> str:
    lines = [f"{tl['style']} | {tl['aspect']} | {tl['duration']:.1f}s | {len(tl['clips'])} clips"
             + (f" | music {tl['music']['path']} @ {tl['music'].get('tempo', 0):.0f} BPM" if tl.get("music") else "")]
    for c in tl["clips"]:
        fx = []
        if c["speed"] != 1:
            fx.append(f"{c['speed']:.2f}x")
        if c["zoom"]["type"] != "none":
            fx.append(c["zoom"]["type"])
        if c["transition"]["type"] != "cut":
            fx.append(f"->{c['transition']['type']}")
        lines.append(f"  #{c['id']:<2} {c['start']:6.2f}s +{c['length']:.2f}s  {c['source']} "
                     f"[{c['src_in']:.2f}-{c['src_out']:.2f}] {' '.join(fx)}")
    return "\n".join(lines)
