"""Rule-based editing planner: style rules + analysis -> timeline. Deterministic for a given seed.
Claude (editing/ai.py) can then refine the result; the planner alone always yields a valid edit."""
from __future__ import annotations

import copy
import random
import re
from pathlib import Path

from analysis.audio import music_analysis
from core import log
from core.config import rel, resolve, settings, style as load_style
from editing.timeline import normalize, validate
from ingestion.discover import find_music

logger = log.get("planner")

HOOK_WORDS = re.compile(
    r"\b(secret|never|always|nobody|everyone|mistake|truth|why|how|stop|best|worst|biggest|only|"
    r"you|imagine|actually|important|first|million|money|free|fail|win)\b|\?|!|\d", re.I)


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def plan(analyses: list[dict], style_name: str, duration: float | None = None, aspect: str = "9:16",
         music: str | None = "auto", overrides: dict | None = None, project: str = "adhoc",
         seed: int = 7, title: str | None = None, moment: dict | None = None) -> dict:
    if not analyses:
        raise ValueError("No analyzed footage to plan from")
    st = deep_merge(load_style(style_name), overrides or {})
    target = float(duration or st["default_duration"])
    rng = random.Random(f"{project}-{seed}")
    notes = []

    music_info = None
    music_path = _pick_music(music)
    if music_path:
        music_info = music_analysis(music_path)

    has_speech = any((a.get("transcript") or {}).get("segments") for a in analyses)
    mode = st["mode"]
    if mode == "speech" and not has_speech:
        notes.append("No speech found in footage; fell back to visual beat-driven editing.")
        mode = "visual"

    if mode == "speech":
        clips = _plan_speech(analyses, st, target, rng, notes, moment)
        music_start = 0.0
    else:
        music_start, slots = _beat_slots(music_info, st, target, rng)
        clips = _plan_visual(analyses, st, slots, rng, notes)

    cap = st["captions"]
    speech_audible = has_speech and st.get("source_audio", 0) >= 0.5
    captions_on = cap["enabled"] is True or (cap["enabled"] == "auto" and speech_audible)
    tl = {
        "version": 1, "project": project, "style": style_name, "aspect": aspect,
        "fps": settings()["render"]["fps"], "seed": seed, "target_duration": target,
        "clips": clips,
        "music": None if not music_info else {
            "path": music_info["file"], "start": round(music_start, 3), "volume": st["music"]["volume"],
            "duck": st["music"].get("duck_under_speech", True), "tempo": music_info["tempo"],
            "drop": music_info["drop"], "fade_out": 1.5,
        },
        "source_audio": st.get("source_audio", 1.0),
        "grade": st["grade"],
        "captions": {"enabled": bool(captions_on), "preset": cap["preset"]},
        "titles": [],
        "sfx": [],
        "sfx_settings": st.get("sfx", {}),
        "notes": notes,
    }
    if title:
        tl["titles"].append({"start": 0.0, "end": min(2.5, target * 0.3), "text": title,
                             "preset": "cinematic_title" if style_name in ("cinematic", "movie") else "bold",
                             "position": 0.3})
    if st.get("cta"):
        tl["titles"].append({"start": max(0.0, target - 2.5), "end": target, "text": st["cta"],
                             "preset": "bold", "position": 0.45})
    tl = normalize(tl)
    errs = validate(tl)
    if errs:
        raise ValueError("Planner produced an invalid timeline: " + "; ".join(errs))
    logger.info("Planned %s: %d clips, %.1fs", style_name, len(tl["clips"]), tl["duration"])
    return tl


def _pick_music(music: str | None) -> Path | None:
    if not music or music == "none":
        return None
    if music == "auto":
        tracks = find_music()
        return tracks[0] if tracks else None
    p = resolve(music)
    if not p.exists():
        raise FileNotFoundError(f"Music file not found: {music}")
    return p


# ---------------------------------------------------------------- visual (beat-driven) mode

def _beat_slots(m: dict | None, st: dict, target: float, rng: random.Random) -> tuple[float, list[float]]:
    """Return (music_start, [slot lengths]) so cuts land on beats."""
    lo, hi = st["clip"]["min"], st["clip"]["max"]
    if not m or len(m["beats"]) < 4:
        slots, t = [], 0.0
        while t < target - 0.3:
            L = min(rng.uniform(lo, hi), target - t)
            slots.append(L)
            t += L
        return 0.0, slots
    beats = m["beats"]
    period = (beats[-1] - beats[0]) / max(1, len(beats) - 1)
    hook_style = st["order"] in ("hook", "score")
    start = m["drop"] if hook_style and m["drop"] + target <= m["duration"] else 0.0
    if not hook_style and m["downbeats"]:
        start = m["downbeats"][0] if m["downbeats"][0] < 2 else 0.0
    if start + target > m["duration"] and m["duration"] > target:
        start = max(0.0, m["duration"] - target)
    # Beat grid relative to music start; extend by tempo if the track loops / ends early.
    grid = [b - start for b in beats if b >= start]
    while grid and grid[-1] < target + hi:
        grid.append(grid[-1] + period)
    if not grid:
        grid = [i * period for i in range(int((target + hi) / period) + 1)]
    drop_rel = m["drop"] - start if m.get("drop") is not None else None
    n = max(1, int(st.get("beats_per_cut", 2)))
    cuts, t, idx = [0.0], 0.0, 0
    while t < target - 0.3:
        per = max(1, n // 2) if drop_rel is not None and t >= drop_rel > 0 else n  # faster after drop
        cand = [g for g in grid if g > t + lo * 0.95]
        if not cand:
            break
        nxt = cand[min(per - 1, len(cand) - 1)]
        if nxt - t > hi:  # too long: take the last beat that keeps the clip under max
            under = [g for g in cand if g - t <= hi]
            nxt = under[-1] if under else t + hi
        nxt = min(nxt, target)
        if target - nxt < lo:  # avoid a tiny final clip
            nxt = target
        cuts.append(nxt)
        t = nxt
        idx += 1
    return start, [round(b - a, 4) for a, b in zip(cuts, cuts[1:]) if b - a > 0.05]


def _score(w: dict, weights: dict) -> float:
    feat = {"motion": w["motion"], "sharpness": w["sharpness"], "brightness": w["exposure"],
            "faces": w["faces"], "audio": max(w["audio"], w["speech"])}
    return sum(weights.get(k, 0) * v for k, v in feat.items())


def _plan_visual(analyses: list[dict], st: dict, slots: list[float], rng: random.Random, notes: list) -> list[dict]:
    weights = st["weights"]
    typical = sum(slots) / len(slots)
    step = max(0.25, typical)  # candidate moments every `step` seconds inside each analysis window
    cands = []
    for si, a in enumerate(analyses):
        for w in a["windows"]:
            t = w["start"] + min(step, w["end"] - w["start"]) / 2
            while t < w["end"]:
                scene = next((s for s in a["scenes"] if s["start"] <= t < s["end"]),
                             a["scenes"][0] if a["scenes"] else {"id": 0, "start": 0, "end": a["metadata"]["duration"]})
                cands.append({"src": si, "a": a, "center": t, "score": _score(w, weights),
                              "scene": scene, "fx": w["fx"], "fy": w["fy"], "motion": w["motion"]})
                t += step
    if not cands:
        raise ValueError("Footage has no analyzable windows")
    chosen, used_scene, prev = [], {}, None
    for _ in slots:
        def value(c):
            v = c["score"] + rng.uniform(0, 0.03)
            v -= 0.12 * used_scene.get((c["src"], c["scene"]["id"]), 0)
            if prev and len(analyses) > 1 and c["src"] == prev["src"]:
                v -= 0.05
            return v
        free = [c for c in cands if all(c["src"] != x["src"] or abs(c["center"] - x["center"]) >= typical
                                        for x in chosen)]
        if not free:  # footage exhausted: allow reuse rather than fail
            free = cands
            if "reuse" not in notes:
                notes.append("reuse")
        best = max(free, key=value)
        chosen.append(best)
        key = (best["src"], best["scene"]["id"])
        used_scene[key] = used_scene.get(key, 0) + 1
        prev = best
    if "reuse" in notes:
        notes.remove("reuse")
        notes.append("Not enough unique footage for the target duration; some moments are reused.")

    order = st["order"]
    chrono = lambda c: (c["src"], c["center"])
    if order == "chronological":
        chosen.sort(key=chrono)
    elif order == "hook":
        hook = max(chosen, key=lambda c: c["score"])
        rest = sorted([c for c in chosen if c is not hook], key=chrono)
        chosen = [hook] + rest
    else:  # score: strongest first, second strongest saved for the ending
        chosen.sort(key=lambda c: -c["score"])
        if len(chosen) > 2:
            chosen.append(chosen.pop(1))

    tr_cfg, sp, zm = st["transitions"], st["speed"], st["zoom"]
    clips = []
    for i, (cand, L) in enumerate(zip(chosen, slots)):
        speed = sp["base"]
        reason = f"score {cand['score']:.2f}"
        ramp = rng.random() < sp.get("ramp_probability", 0) and L >= 1.2
        if not ramp and cand["motion"] > 0.5 and rng.random() < sp.get("slowmo_probability", 0):
            speed, reason = sp["slowmo"], reason + ", slow-mo on high motion"
        ttype = "cut"
        if rng.random() < tr_cfg["probability"]:
            ttype = rng.choice(tr_cfg["types"])
        zoom = {"type": "none", "amount": 0.0}
        if zm["type"] != "none" and rng.random() < zm["probability"]:
            zoom = {"type": zm["type"], "amount": zm["amount"]}
        a = cand["a"]
        span = (L + tr_cfg["duration"]) * speed
        sc = cand["scene"]
        lo, hi = (sc["start"], sc["end"]) if sc["end"] - sc["start"] >= span else (0.0, a["metadata"]["duration"])
        src_in = min(max(lo, cand["center"] - span / 2), max(lo, hi - span))
        base = {"source": a["file"], "reframe": {"mode": st["reframe"], "fx": cand["fx"], "fy": cand["fy"]}}
        if ramp:  # speed ramp = 3 contiguous sub-clips (normal -> slow -> normal), hard cuts between
            parts = [(0.3 * L, 1.0), (0.4 * L, sp["slowmo"]), (0.3 * L, 1.0)]
            cur = src_in
            for j, (pl, ps) in enumerate(parts):
                clips.append({**copy.deepcopy(base), "src_in": cur, "length": pl, "speed": ps,
                              "transition": {"type": ttype if j == 2 else "cut", "duration": tr_cfg["duration"]},
                              "zoom": zoom if j == 1 else {"type": "none", "amount": 0.0},
                              "reason": f"{reason}, speed ramp part {j + 1}/3"})
                cur += pl * ps
        else:
            clips.append({**base, "src_in": src_in, "length": L, "speed": speed,
                          "transition": {"type": ttype, "duration": tr_cfg["duration"]},
                          "zoom": zoom, "reason": reason})
    return clips


# ---------------------------------------------------------------- speech (transcript-driven) mode

def _unit_score(seg: dict, a: dict) -> float:
    e = a.get("energy") or []
    hop = a.get("energy_hop", 0.1)
    span = e[int(seg["start"] / hop): int(seg["end"] / hop) + 1]
    energy = sum(span) / len(span) if span else 0.5
    dur = max(0.3, seg["end"] - seg["start"])
    density = min(1.0, len(seg["words"]) / dur / 3.5)  # ~3.5 words/s is energetic speech
    hook = min(1.0, len(HOOK_WORDS.findall(seg["text"])) / 3)
    return 0.4 * energy + 0.3 * density + 0.3 * hook


def find_moments(analyses: list[dict], target: float, count: int = 10) -> list[dict]:
    """Best non-overlapping contiguous transcript runs near `target` seconds, best first.
    Each: {source, start, end, score, text}."""
    cands = []
    for a in analyses:
        segs = [s for s in (a.get("transcript") or {}).get("segments", []) if s["words"]]
        scores = [_unit_score(s, a) for s in segs]
        for i in range(len(segs)):
            for j in range(i, len(segs)):
                dur = segs[j]["end"] - segs[i]["start"]
                if dur > target * 1.25 and j > i:
                    break
                fit = 1 - abs(target - dur) / target
                val = sum(scores[i:j + 1]) / (j - i + 1) + 0.6 * fit + 0.25 * scores[i]  # strong opener bonus
                cands.append((val, a, i, j, segs))
    cands.sort(key=lambda c: -c[0])
    picked: list[dict] = []
    for val, a, i, j, segs in cands:
        s, e = segs[i]["start"], segs[j]["end"]
        if any(m["source"] == a["file"] and s < m["end"] and e > m["start"] for m in picked):
            continue
        picked.append({"source": a["file"], "start": round(s, 3), "end": round(e, 3), "score": round(val, 3),
                       "text": " ".join(x["text"] for x in segs[i:j + 1])})
        if len(picked) >= count:
            break
    return picked


def _plan_speech(analyses: list[dict], st: dict, target: float, rng: random.Random, notes: list,
                 moment: dict | None = None) -> list[dict]:
    # 1) the moment: given explicitly (top-clips / user) or the best run near the target duration
    m = moment or (find_moments(analyses, target, 1) or [None])[0]
    if m is None:
        raise ValueError("No usable speech found for a speech-driven edit")
    a = next(x for x in analyses if x["file"] == m["source"])
    segs = [s for s in a["transcript"]["segments"]
            if s["words"] and s["end"] > m["start"] + 0.05 and s["start"] < m["end"] - 0.05]
    words = [w for s in segs for w in s["words"] if m["start"] - 0.05 <= w["start"] and w["end"] <= m["end"] + 0.05]
    max_pause = st.get("max_pause", 0.45)
    pad = 0.08
    dur_src = a["metadata"]["duration"]

    # 2) jump cuts: split wherever the speaker pauses longer than max_pause
    spans, cur = [], [words[0]]
    for prev, w in zip(words, words[1:]):
        if w["start"] - prev["end"] > max_pause:
            spans.append(cur)
            cur = []
        cur.append(w)
    spans.append(cur)
    zm, clips = st["zoom"], []
    zoomed = False
    for sp_words in spans:
        s = max(0.0, sp_words[0]["start"] - pad)
        e = min(dur_src, sp_words[-1]["end"] + pad)
        # split long spans at word boundaries so no clip exceeds clip.max
        pieces, ps = [], s
        for w in sp_words:
            if w["end"] - ps > st["clip"]["max"]:
                pieces.append((ps, w["start"]))
                ps = w["start"]
        pieces.append((ps, e))
        # also split at camera cuts so every piece gets its own reframing focus
        cuts = [sc["start"] for sc in a["scenes"][1:]]
        split = []
        for ps, pe in pieces:
            inner = [c for c in cuts if ps + 0.3 < c < pe - 0.3]
            for c in inner:
                split.append((ps, c))
                ps = c
            split.append((ps, pe))
        # and where the active speaker changes inside a shot (cut to whoever is talking)
        split = [q for ps, pe in split for q in _speaker_splits(a, ps, pe, sp_words)]
        for ps, pe in split:
            if pe - ps < 0.25:
                continue
            fx, fy = _focus(a, ps, pe)
            zoom = {"type": "none", "amount": 0.0}
            if zm["type"] != "none" and rng.random() < zm["probability"] and not zoomed:
                zoom = {"type": zm["type"], "amount": zm["amount"]}
            zoomed = zoom["type"] != "none" and zm["type"] == "punch"  # alternate punch-ins like a 2-cam edit
            clips.append({"source": a["file"], "src_in": ps, "length": pe - ps, "speed": 1.0,
                          "transition": {"type": "cut", "duration": 0.0}, "zoom": zoom,
                          "reframe": {"mode": st["reframe"], "fx": fx, "fy": fy},
                          "reason": "speech segment (silence removed)"})
    removed = (segs[-1]["end"] - segs[0]["start"]) - sum(c["length"] for c in clips)
    if removed > 0.3:
        notes.append(f"Removed {removed:.1f}s of pauses via jump cuts.")
    return clips


def _speaker_splits(a: dict, s: float, e: float, words: list[dict], min_len: float = 1.2) -> list[tuple]:
    """Split [s, e] where the active speaker (focus_track kind 3) switches sides for >= min_len,
    snapped to the nearest gap between words so audio is never cut mid-word."""
    track = [p for p in a.get("focus_track", []) if s <= p[0] <= e and p[3] == 3]
    if len(track) < 4:
        return [(s, e)]
    cuts, cur, last = [], track[0][1], s
    for i, p in enumerate(track):
        if abs(p[1] - cur) > 0.2:
            ahead = [q for q in track[i:] if q[0] <= p[0] + min_len]
            if ahead and all(abs(q[1] - p[1]) < 0.15 for q in ahead) and p[0] - last >= min_len \
                    and e - p[0] >= min_len:
                gaps = [(w1["end"] + w2["start"]) / 2 for w1, w2 in zip(words, words[1:])
                        if s < w1["end"] and w2["start"] < e]
                t = min(gaps, key=lambda g: abs(g - p[0]), default=p[0])
                if abs(t - p[0]) < 0.6 and t - last >= 0.8:
                    cuts.append(round(t, 3))
                    last = t
            cur = p[1]
    bounds = [s] + cuts + [e]
    return list(zip(bounds, bounds[1:]))


def _focus(a: dict, s: float, e: float) -> tuple[float, float]:
    ws = [w for w in a["windows"] if w["end"] > s and w["start"] < e]
    face = [w for w in ws if w["faces"] > 0.3] or ws
    if not face:
        return 0.5, 0.45
    return (sum(w["fx"] for w in face) / len(face), sum(w["fy"] for w in face) / len(face))
