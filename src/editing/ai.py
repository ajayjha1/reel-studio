"""Claude as the editing brain.

Backends (settings.ai.backend):
  cli  -> `claude -p` (Claude Code CLI; uses your Claude Code login, reads this repo's CLAUDE.md/skills)
  api  -> Anthropic SDK with ANTHROPIC_API_KEY from the environment (never stored in files)
  auto -> cli if `claude` is on PATH, else api if ANTHROPIC_API_KEY is set, else disabled.
Every AI result is merged into the timeline, re-normalized and validated; on any failure the
rule-based timeline is kept, so AI can improve an edit but never break it.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

from core import log
from core.config import ROOT, resolve, settings, style as load_style
from editing.timeline import XFADE, normalize, validate

logger = log.get("ai")


class AIUnavailable(RuntimeError):
    pass


def backend() -> str | None:
    cfg = settings()["ai"]
    if not cfg.get("enabled", True) or cfg.get("backend") == "off":
        return None
    b = cfg.get("backend", "auto")
    if b in ("cli", "auto") and shutil.which("claude"):
        return "cli"
    if b in ("api", "auto") and os.environ.get("ANTHROPIC_API_KEY"):
        return "api"
    return None


def ask(prompt: str, images: list[Path] | None = None) -> str:
    b = backend()
    cfg = settings()["ai"]
    if b == "cli":
        cmd = ["claude", "-p", "--output-format", "json"]
        if images:  # the CLI reads image files itself
            cmd += ["--allowedTools", "Read"]
            prompt += "\n\nImage files to inspect with the Read tool:\n" + "\n".join(str(p) for p in images)
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=cfg["timeout"],
                              cwd=ROOT, encoding="utf-8")
        if proc.returncode != 0:
            raise AIUnavailable(f"claude CLI failed: {proc.stderr.strip()[-500:]}")
        try:
            return json.loads(proc.stdout).get("result", "")
        except json.JSONDecodeError:
            return proc.stdout
    if b == "api":
        import anthropic

        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
        content: list[dict] = []
        for p in images or []:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.b64encode(p.read_bytes()).decode()}})
        content.append({"type": "text", "text": prompt})
        resp = client.beta.messages.create(
            model=cfg.get("model", "claude-opus-5-5"), max_tokens=16000,
            output_config={"effort": cfg.get("effort", "medium")},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            messages=[{"role": "user", "content": content}],
        )
        if resp.stop_reason == "refusal":
            raise AIUnavailable("Claude declined the request")
        return "".join(b.text for b in resp.content if b.type == "text")
    raise AIUnavailable("No AI backend: install Claude Code (`claude`) or set ANTHROPIC_API_KEY")


def extract_json(text: str) -> dict:
    """First balanced {...} object in text (Claude may wrap JSON in prose or ```json fences)."""
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    raise ValueError("No JSON object found in AI response")


def _skill_text(style_name: str) -> str:
    p = ROOT / "Skills" / load_style(style_name)["skill"] / "SKILL.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def footage_brief(analyses: list[dict], max_segments: int = 120) -> str:
    out = []
    for a in analyses:
        m = a["metadata"]
        out.append(f"SOURCE {a['file']}: {m['duration']:.1f}s {m['width']}x{m['height']} {m['orientation']}, "
                   f"type={a['summary']['content_type']}, speech={a['summary']['speech_ratio']:.0%}")
        for s in a["scenes"][:60]:
            desc = f" — {s['description']}" if s.get("description") else ""
            out.append(f"  scene {s['id']} {s['start']:.1f}-{s['end']:.1f}s motion={s['motion']:.3f} "
                       f"faces={s['faces']:.0%}{desc}")
        hl = ", ".join(f"{h['start']:.0f}-{h['end']:.0f}s({h['score']:.2f})" for h in a["highlights"][:12])
        out.append(f"  highlights: {hl}")
        segs = (a.get("transcript") or {}).get("segments", [])
        for s in segs[:max_segments]:
            out.append(f"  [{s['start']:.2f}-{s['end']:.2f}] {s['text']}")
        if len(segs) > max_segments:
            out.append(f"  ... {len(segs) - max_segments} more transcript segments omitted")
    return "\n".join(out)


def _editable_view(tl: dict) -> dict:
    keep = ("source", "src_in", "length", "speed", "transition", "zoom", "reframe", "reason")
    return {
        "clips": [{k: c[k] for k in keep if k in c} for c in tl["clips"]],
        "titles": tl.get("titles", []),
        "captions": {k: tl["captions"][k] for k in ("enabled", "preset")},
        "grade": tl["grade"], "source_audio": tl.get("source_audio"),
        "music": {k: tl["music"][k] for k in ("start", "volume", "duck")} if tl.get("music") else None,
    }


_RULES = f"""Return ONLY one JSON object with the same keys as CURRENT TIMELINE (clips, titles, captions,
grade, source_audio, music). Rules:
- clips play in array order; "length" = seconds on the output timeline; "src_in" = seconds in source;
  "speed" 0.25-4 (slow motion < 1); a speed ramp = consecutive clips from contiguous source with
  different speeds joined by "cut".
- transition.type is "cut" or one of: {", ".join(sorted(XFADE))}; transition.duration <= 0.4 * length.
- zoom.type: none | slow_in | slow_out | punch (amount 0-0.3). reframe.mode: crop | blur_fill | fit.
  reframe.auto=true (default) makes the crop follow the detected speaker/subject per clip — keep it.
  Only set auto=false with explicit fx/fy (0-1) if you must force a specific framing.
- Keep total length near the target. Only use sources and time ranges that exist in FOOTAGE.
- titles: [{{"start","end","text","preset","position"}}] presets: minimal, bold, anime, podcast, clean,
  cinematic_title; position = vertical center 0-1.
- music: you may change start (seconds into the track), volume, duck. Do not invent music files.
- Keep cut points close to the current ones when music is present: they are on the beat."""


def _apply(tl: dict, edit: dict) -> dict:
    new = dict(tl)
    for k in ("clips", "titles", "grade", "source_audio"):
        if k in edit and edit[k] is not None:
            new[k] = edit[k]
    if isinstance(edit.get("captions"), dict):
        new["captions"] = {**tl["captions"], **{k: edit["captions"][k] for k in ("enabled", "preset")
                                                if k in edit["captions"]}}
    if tl.get("music") and isinstance(edit.get("music"), dict):
        new["music"] = {**tl["music"], **{k: edit["music"][k] for k in ("start", "volume", "duck")
                                          if k in edit["music"]}}
    if "music" in edit and edit["music"] is None:
        new["music"] = None
    for c in new["clips"]:
        if not resolve(c["source"]).exists():
            raise ValueError(f"AI referenced unknown source {c['source']}")
    new = normalize(new)
    errs = validate(new)
    if errs:
        raise ValueError("; ".join(errs))
    return new


def refine(tl: dict, analyses: list[dict], brief: str = "") -> tuple[dict, str]:
    """Ask Claude to improve a rule-based plan. Returns (timeline, note)."""
    prompt = f"""You are the senior editor of ReelStudio, refining an automatically generated Instagram Reel edit.

STYLE GUIDE ({tl['style']}):
{_skill_text(tl['style'])}

CREATIVE BRIEF: {brief or '(none — follow the style guide)'}
TARGET DURATION: {tl.get('target_duration', tl['duration'])}s

FOOTAGE:
{footage_brief(analyses)}

MUSIC: {json.dumps({k: tl['music'][k] for k in ('path', 'start', 'tempo', 'drop')}) if tl.get('music') else 'none'}

CURRENT TIMELINE:
{json.dumps(_editable_view(tl), indent=1)}

Improve the edit: strongest hook in the first 1.5s, better moment selection, pacing and transitions that
follow the style guide, a satisfying ending. Add a short on-screen hook title only if it clearly helps.
Put a one-line reason in each clip. Also include "note": one sentence summarizing what you changed.
{_RULES}"""
    edit = extract_json(ask(prompt))
    return _apply(tl, edit), edit.get("note", "Refined by Claude")


def revise(tl: dict, instruction: str, analyses: list[dict]) -> tuple[dict, str]:
    """Apply a natural-language editing instruction (e.g. 'make the intro punchier, no captions')."""
    prompt = f"""You are the editor of ReelStudio. Apply the user's change request to this Instagram Reel timeline.
Change only what the request implies; keep everything else as is.

USER REQUEST: {instruction}

STYLE GUIDE ({tl['style']}):
{_skill_text(tl['style'])[:6000]}

FOOTAGE:
{footage_brief(analyses)}

CURRENT TIMELINE:
{json.dumps(_editable_view(tl), indent=1)}

Also include "note": one sentence describing the change.
{_RULES}"""
    edit = extract_json(ask(prompt))
    return _apply(tl, edit), edit.get("note", f"Applied: {instruction}")


def describe_scenes(analysis: dict, limit: int = 24) -> None:
    """Optional: Claude looks at scene thumbnails and adds description/tags/quality to each scene."""
    scenes = [s for s in analysis["scenes"] if s.get("thumb")][:limit]
    if not scenes or not backend():
        return
    imgs = [resolve(s["thumb"]) for s in scenes]
    prompt = ("These are thumbnails of scenes from one video, in order: "
              + ", ".join(f"scene {s['id']}" for s in scenes)
              + ". For each scene return a short visual description, 3-6 tags and an aesthetic quality "
                "score 0-1 for use in a short-form social edit. Return ONLY JSON: "
                '{"scenes": {"<id>": {"description": str, "tags": [str], "quality": float}}}')
    try:
        data = extract_json(ask(prompt, images=imgs)).get("scenes", {})
    except Exception as e:  # descriptions are optional enrichment
        logger.warning("Scene description failed: %s", e)
        return
    for s in analysis["scenes"]:
        d = data.get(str(s["id"]))
        if d:
            s.update({k: d[k] for k in ("description", "tags", "quality") if k in d})


def pick_moments(candidates: list[dict], count: int, style_name: str, target: float) -> list[dict]:
    """Claude chooses the best `count` self-contained moments from rule-based candidates, may trim
    them to sentence boundaries, and writes a short hook title for each."""
    listing = "\n".join(f"#{i} [{c['source']} {c['start']:.2f}-{c['end']:.2f}s, score {c['score']:.2f}] {c['text']}"
                        for i, c in enumerate(candidates))
    prompt = f"""You are choosing clips from a long recording for Instagram Reels (style: {style_name}, target ~{target:.0f}s).

STYLE GUIDE:
{_skill_text(style_name)[:5000]}

CANDIDATE MOMENTS (transcript of each):
{listing}

Pick the {count} best clips: each must make sense without context, open with a hook in its first sentence,
and end on a complete thought (payoff/punchline). You may tighten start/end (stay inside the candidate's
range) so the clip starts on the hook line and ends at a sentence end. Rank best first.
Return ONLY JSON: {{"clips": [{{"candidate": <index>, "start": <sec>, "end": <sec>,
"title": "<2-6 word on-screen hook title>", "why": "<one sentence>"}}]}}"""
    data = extract_json(ask(prompt)).get("clips", [])
    out = []
    for c in data[:count]:
        base = candidates[int(c["candidate"])]
        s = min(max(float(c.get("start", base["start"])), base["start"]), base["end"] - 3)
        e = max(min(float(c.get("end", base["end"])), base["end"]), s + 3)
        out.append({**base, "start": round(s, 3), "end": round(e, 3), "title": c.get("title"), "why": c.get("why", "")})
    return out
