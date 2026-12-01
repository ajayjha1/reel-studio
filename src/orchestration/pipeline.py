"""The editing workflow, with a hard approval gate:

  analyze -> plan (rules + Claude) -> render draft -> QC -> AWAIT APPROVAL
      ^                                                    |
      +------------- revise(instruction) <-----------------+
  approve(version) -> export_final()  (final MP4 is only ever written here)

Nothing is ever published or uploaded anywhere: the output is a local file.
"""
from __future__ import annotations

from analysis.analyze import analyze_file
from core import log
from core.config import path, rel, resolve
from editing import ai, rules
from editing.planner import deep_merge, plan
from orchestration.project import Project
from quality_control import qc
from rendering.render import render

logger = log.get("pipeline")


class ApprovalRequired(RuntimeError):
    pass


def _analyze_sources(p: Project) -> list[dict]:
    p.set_status("analyzing", "analyzing footage", 0.0)
    out = []
    n = len(p.data["sources"])
    for i, s in enumerate(p.data["sources"]):
        out.append(analyze_file(resolve(s), progress=lambda v, m, i=i, s=s: p.progress(
            0.3 * (i + v) / n, f"analyzing {s.split('/')[-1]}: {m}")))
    return out


def _plan(p: Project, analyses: list[dict], extra: dict | None = None) -> dict:
    d = p.data
    extra = extra or {}
    return plan(analyses, d["style"], extra.get("duration", d["duration"]), d["aspect"],
                extra.get("music", d["music"]), overrides=d["overrides"], project=d["id"],
                seed=d["seed"], title=extra.get("title", d.get("title")), moment=d.get("moment"))


def _render_draft(p: Project) -> None:
    v = p.data["current_version"]
    tl = p.timeline(v)
    out = path("drafts") / f"{p.id}_v{v}.mp4"
    p.set_status("rendering", "rendering draft", 0.4)
    render(tl, out, "draft", progress=lambda x, m: p.progress(0.4 + 0.55 * x, f"draft: {m}"))
    p.progress(0.96, "quality check")
    report = qc.check(out, tl, "draft")
    ver = p.data["versions"][v - 1]
    ver["draft"], ver["qc"] = rel(out), report
    p.set_status("awaiting_approval", "draft ready — review and approve, revise or reject", 1.0)
    p.log("draft", f"v{v} rendered -> {rel(out)}; QC {'passed' if report['passed'] else 'FAILED'}"
          + (f" ({'; '.join(report['issues'] + report['warnings'])})" if report["issues"] or report["warnings"] else ""))


def generate(p: Project) -> Project:
    """Full first pass for a new project."""
    try:
        analyses = _analyze_sources(p)
        p.set_status("planning", "planning edit", 0.3)
        tl = _plan(p, analyses)
        origin, note = "planner", "; ".join(tl.get("notes", []))
        if p.data.get("use_ai", True) and ai.backend():
            p.progress(0.33, f"Claude is refining the edit ({ai.backend()})")
            try:
                tl, note = ai.refine(tl, analyses, p.data.get("brief", ""))
                origin = "planner+claude"
            except Exception as e:  # AI is an enhancement; the rule-based plan stands on its own
                logger.warning("AI refinement skipped: %s", e)
                note = f"AI refinement skipped ({e}). " + note
        p.add_version(tl, origin, note=note)
        _render_draft(p)
    except Exception as e:
        logger.exception("generate failed for %s", p.id)
        p.data["error"] = str(e)
        p.set_status("error", f"failed: {e}")
        p.log("error", str(e))
        raise
    return p


def revise(p: Project, instruction: str, use_ai: bool | None = None) -> Project:
    """Apply editing instructions to the current version and re-render a new draft."""
    try:
        p.log("revision_requested", instruction)
        p.set_status("planning", "applying changes", 0.05)
        analyses = [analyze_file(resolve(s)) for s in p.data["sources"]]
        use_ai = p.data.get("use_ai", True) if use_ai is None else use_ai
        tl, origin, note = None, "", ""
        if use_ai and ai.backend():
            p.progress(0.1, "Claude is applying your changes")
            try:
                tl, note = ai.revise(p.timeline(), instruction, analyses)
                origin = "claude"
            except Exception as e:
                logger.warning("AI revision failed, using rules: %s", e)
                note = f"AI unavailable ({e}); "
        if tl is None:
            ov, args, understood = rules.parse(instruction, p.data["style"])
            if not understood:
                raise ValueError("Could not interpret the instruction without AI. Try e.g. 'faster', '20 seconds', "
                                 "'no captions', 'warmer', 'hard cuts', 'different clips', 'title: My Title'.")
            p.data["overrides"] = deep_merge(p.data["overrides"], ov)
            p.data["seed"] += args.pop("seed_inc", 0)
            for k in ("duration", "music", "title"):
                if k in args:
                    p.data[k] = args[k]
            tl = _plan(p, analyses)
            origin, note = "rules", note + "applied: " + ", ".join(understood)
        p.add_version(tl, origin, instruction=instruction, note=note)
        _render_draft(p)
    except Exception as e:
        logger.exception("revise failed for %s", p.id)
        p.data["error"] = str(e)
        p.set_status("error", f"revision failed: {e}")
        p.log("error", str(e))
        raise
    return p


def apply_timeline(p: Project, tl: dict, note: str = "manual edit") -> Project:
    """Use a hand/Claude-edited timeline as a new version: normalize, validate, render a draft."""
    from editing.timeline import normalize, validate
    tl = normalize({**p.timeline(), **tl})
    errs = validate(tl)
    if errs:
        raise ValueError("Invalid timeline: " + "; ".join(errs))
    p.add_version(tl, "manual", note=note)
    _render_draft(p)
    return p


def top_clips(sources: list[str], style: str, count: int = 5, duration: float = 45, aspect: str = "9:16",
              music: str | None = "none", use_ai: bool = True, progress=None) -> list[Project]:
    """Find the best `count` moments in long recordings and create + render one project per moment.
    Every clip is a separate draft that still needs its own approval before export."""
    from editing.planner import find_moments
    report = progress or (lambda v, m: None)
    analyses = []
    for i, s in enumerate(sources):
        analyses.append(analyze_file(resolve(s), progress=lambda v, m, i=i: report(
            0.3 * (i + v) / len(sources), f"analyzing: {m}")))
    cands = find_moments(analyses, duration, max(count * 3, 10))
    if not cands:
        raise ValueError("No speech found — top clips needs footage with dialogue")
    chosen = None
    if use_ai and ai.backend():
        report(0.32, "Claude is picking the best moments")
        try:
            chosen = ai.pick_moments(cands, count, style, duration)
        except Exception as e:
            logger.warning("AI moment picking failed, using rule ranking: %s", e)
    chosen = chosen or [{**c, "title": None, "why": f"rule score {c['score']}"} for c in cands[:count]]
    projects = []
    for k, m in enumerate(chosen):
        name = f"Clip {k + 1}: {m.get('title') or m['text'][:40]}"
        p = Project.create(name, [m["source"]], style, round(m["end"] - m["start"]), aspect, music,
                           brief=f"Use only the moment {m['start']:.1f}-{m['end']:.1f}s. {m.get('why', '')}",
                           title=m.get("title"), use_ai=use_ai)
        p.data["moment"] = {"source": m["source"], "start": m["start"], "end": m["end"]}
        p.log("moment", f"{m['start']:.1f}-{m['end']:.1f}s: {m.get('why', '')}")
        projects.append(p)
    for k, p in enumerate(projects):
        report(0.35 + 0.65 * k / len(projects), f"rendering clip {k + 1}/{len(projects)}")
        try:
            generate(p)
        except Exception as e:  # keep going: one failed clip shouldn't lose the others
            logger.error("top clip %s failed: %s", p.id, e)
    report(1.0, f"{len(projects)} clips ready for review")
    return projects


def approve(p: Project, version: int | None = None) -> Project:
    v = version or p.data["current_version"]
    ver = p.version(v)
    if not ver.get("draft"):
        raise ApprovalRequired("Render and review a draft before approving")
    p.data["approved_version"] = v
    p.set_status("approved", f"v{v} approved — ready to export")
    p.log("approved", f"v{v}")
    return p


def reject(p: Project, reason: str = "") -> Project:
    p.data["approved_version"] = None
    p.set_status("rejected", reason or "rejected — send revision instructions to try again")
    p.log("rejected", reason)
    return p


def export_final(p: Project) -> Project:
    """Render the APPROVED version at full quality into Output/final. Refuses without approval."""
    v = p.data.get("approved_version")
    if not v:
        raise ApprovalRequired("This project has no approved version. Approve a draft first.")
    try:
        tl = p.timeline(v)
        out = p.final_path()
        p.set_status("exporting", "rendering final", 0.0)
        render(tl, out, "final", progress=lambda x, m: p.progress(0.95 * x, f"final: {m}"))
        report = qc.check(out, tl, "final")
        p.progress(0.97, "cover image")
        cover = None
        try:
            from rendering.cover import make_cover
            cover = rel(make_cover(out, tl, out.with_name(out.stem + "_cover.jpg")))
        except Exception as e:  # the cover is a bonus; never fail the export for it
            logger.warning("cover generation failed: %s", e)
        p.data["final"] = {"path": rel(out), "version": v, "qc": report, "cover": cover}
        p.set_status("exported", f"final exported to {rel(out)} (not published anywhere)", 1.0)
        p.log("exported", f"v{v} -> {rel(out)}")
    except Exception as e:
        logger.exception("export failed for %s", p.id)
        p.data["error"] = str(e)
        p.set_status("error", f"export failed: {e}")
        p.log("error", str(e))
        raise
    return p
