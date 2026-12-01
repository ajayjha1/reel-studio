"""ReelStudio command line.

  reelstudio start                      dashboard + folder watcher (the one command you need)
  reelstudio analyze [files] [--force]  analyze footage in Media/RawFootage
  reelstudio styles                     list editing styles
  reelstudio new --style viral --all    create project, plan, render draft, then review interactively
  reelstudio clips --all --count 5       top 5 moments from long recordings, one draft each
  reelstudio list | show <id>
  reelstudio revise <id> "faster, no captions"
  reelstudio approve <id> [--version N] | reject <id> [--reason ..]
  reelstudio apply <id> edited.json     render a hand/Claude-edited timeline as a new version
  reelstudio export <id>                final render (approved versions only)
  reelstudio watch                      only the folder watcher
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from core.config import IS_MAC, IS_WINDOWS, ROOT, rel, styles


def _bar(value: float, msg: str) -> None:
    n = int(value * 30)
    sys.stdout.write(f"\r[{'#' * n}{'.' * (30 - n)}] {value * 100:5.1f}% {msg[:60]:<60}")
    sys.stdout.flush()


def open_file(p: Path) -> None:
    """Preview with the OS default player."""
    if IS_WINDOWS:
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.run(["open", str(p)], check=False)
    else:
        subprocess.run(["xdg-open", str(p)], check=False)


def _run_with_progress(fn, p, *args):
    """Run a pipeline step in a thread, drawing project progress in the terminal."""
    import threading

    from orchestration.project import Project
    err = []
    t = threading.Thread(target=lambda: _safe(fn, err, p, *args))
    t.start()
    while t.is_alive():
        d = Project.load(p.id).data
        _bar(d["progress"]["value"], f"{d['status']}: {d['progress']['message']}")
        time.sleep(0.5)
    print()
    if err:
        raise SystemExit(f"Error: {err[0]}")
    return p.reload()


def _safe(fn, err, *args):
    try:
        fn(*args)
    except Exception as e:
        err.append(e)


def _print_project(p) -> None:
    from editing.timeline import summary
    d = p.data
    print(f"\n{d['name']}  [{d['id']}]  style={d['style']}  status={d['status']}")
    if d["current_version"]:
        ver = p.version()
        print(summary(p.timeline()))
        if ver.get("note"):
            print(f"Note: {ver['note']}")
        if ver.get("qc"):
            q = ver["qc"]
            print(f"QC: {'PASS' if q['passed'] else 'FAIL'} {q['duration']}s {q['resolution']} "
                  f"{q['loudness_lufs']} LUFS " + " | ".join(q["issues"] + q["warnings"]))
        if ver.get("draft"):
            print(f"Draft: {ver['draft']}")
    if d.get("final"):
        print(f"FINAL: {d['final']['path']}")


def review_loop(p) -> None:
    """Show preview, then ask for approval / revision instructions. Nothing is exported without 'a'."""
    from orchestration import pipeline
    while True:
        p.reload()
        _print_project(p)
        draft = p.draft_path()
        if draft and draft.exists():
            open_file(draft)
        ans = input("\n[a]pprove & export  [r]evise  [x] reject  [q]uit (decide later): ").strip().lower()
        if ans == "a":
            pipeline.approve(p)
            _run_with_progress(pipeline.export_final, p)
            print(f"\nExported: {p.reload().data['final']['path']}  (saved locally — nothing was published)")
            return
        if ans == "r":
            instr = input("What should change? ").strip()
            if instr:
                _run_with_progress(pipeline.revise, p, instr)
        elif ans == "x":
            pipeline.reject(p, input("Reason (optional): ").strip())
            print("Rejected. Use `reelstudio revise` later to try again.")
            return
        elif ans == "q":
            print(f"Later: reelstudio approve {p.id} && reelstudio export {p.id}")
            return


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="reelstudio", description="AI-assisted Instagram Reels editor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start")
    sub.add_parser("ui")
    sub.add_parser("watch")
    sub.add_parser("styles")
    sub.add_parser("list")
    a = sub.add_parser("analyze")
    a.add_argument("files", nargs="*")
    a.add_argument("--force", action="store_true")
    n = sub.add_parser("new")
    n.add_argument("--style", required=True, choices=list(styles()))
    n.add_argument("--sources", nargs="*", default=[], help="files (default: --all)")
    n.add_argument("--all", action="store_true", help="use every video in Media/RawFootage")
    n.add_argument("--duration", type=float)
    n.add_argument("--aspect", default="9:16", choices=["9:16", "4:5", "1:1", "16:9"])
    n.add_argument("--music", default="auto", help="'auto', 'none' or a path")
    n.add_argument("--brief", default="")
    n.add_argument("--title")
    n.add_argument("--name")
    n.add_argument("--no-ai", action="store_true")
    n.add_argument("--no-review", action="store_true", help="stop after the draft (no interactive prompt)")
    tc = sub.add_parser("clips", help="find the top N moments in long recordings, one draft each")
    tc.add_argument("--sources", nargs="*", default=[])
    tc.add_argument("--all", action="store_true")
    tc.add_argument("--count", type=int, default=5)
    tc.add_argument("--style", default="podcast", choices=list(styles()))
    tc.add_argument("--duration", type=float, default=45)
    tc.add_argument("--aspect", default="9:16", choices=["9:16", "4:5", "1:1", "16:9"])
    tc.add_argument("--music", default="none")
    tc.add_argument("--no-ai", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("id")
    r = sub.add_parser("revise")
    r.add_argument("id")
    r.add_argument("instruction")
    r.add_argument("--no-ai", action="store_true")
    ap_ = sub.add_parser("approve")
    ap_.add_argument("id")
    ap_.add_argument("--version", type=int)
    rj = sub.add_parser("reject")
    rj.add_argument("id")
    rj.add_argument("--reason", default="")
    tj = sub.add_parser("apply", help="render an edited timeline JSON as a new version")
    tj.add_argument("id")
    tj.add_argument("timeline")
    tj.add_argument("--note", default="manual edit")
    e = sub.add_parser("export")
    e.add_argument("id")
    args = ap.parse_args(argv)

    if args.cmd in ("start", "ui"):
        from orchestration.launcher import launch
        launch(with_watcher=args.cmd == "start")
        return
    if args.cmd == "watch":
        from orchestration.watcher import run_forever
        run_forever()
        return
    if args.cmd == "styles":
        for k, v in styles().items():
            print(f"{k:<14} {v['label']:<20} mode={v['mode']:<7} default {v['default_duration']}s")
        return

    from orchestration import pipeline
    from orchestration.project import Project

    if args.cmd == "analyze":
        from analysis.analyze import analyze_file
        from ingestion.discover import find_videos
        files = [Path(f) for f in args.files] or find_videos()
        if not files:
            print("No videos found in Media/RawFootage")
        for f in files:
            print(f"\n{f.name}")
            res = analyze_file(f, force=args.force, progress=_bar)
            print(f"\n  {res['summary']}")
        return
    if args.cmd == "list":
        for p in Project.all():
            d = p.data
            print(f"{d['id']:<45} {d['style']:<13} {d['status']:<18} v{d['current_version'] or '-'}")
        return
    if args.cmd == "new":
        from ingestion.discover import find_videos
        sources = [rel(Path(s).resolve()) for s in args.sources] or [rel(f) for f in find_videos()]
        if not sources:
            raise SystemExit("No footage. Put videos in Media/RawFootage or pass --sources.")
        p = Project.create(args.name or f"{args.style} reel", sources, args.style, args.duration, args.aspect,
                           args.music, args.brief, args.title, use_ai=not args.no_ai)
        print(f"Project {p.id}")
        _run_with_progress(pipeline.generate, p)
        if args.no_review or not sys.stdin.isatty():
            _print_project(p.reload())
            print(f"\nReview the draft, then: reelstudio approve {p.id} && reelstudio export {p.id}")
        else:
            review_loop(p)
        return

    if args.cmd == "clips":
        from ingestion.discover import find_videos
        sources = [rel(Path(x).resolve()) for x in args.sources] or [rel(f) for f in find_videos()]
        if not sources:
            raise SystemExit("No footage. Put videos in Media/RawFootage or pass --sources.")
        projects = pipeline.top_clips(sources, args.style, args.count, args.duration, args.aspect, args.music,
                                      not args.no_ai, progress=_bar)
        print()
        for p in projects:
            d = p.reload().data
            v = p.version() if d["current_version"] else {}
            print(f"{d['status']:<18} {d['name'][:50]:<50} {v.get('draft') or d.get('error')}")
        print("\nEach clip is a separate project: review, then `reelstudio approve <id>` and `reelstudio export <id>`.")
        return

    p = Project.load(args.id)
    if args.cmd == "show":
        _print_project(p)
    elif args.cmd == "revise":
        _run_with_progress(pipeline.revise, p, args.instruction, not args.no_ai)
        _print_project(p.reload())
    elif args.cmd == "approve":
        pipeline.approve(p, args.version)
        print(f"Approved v{p.data['approved_version']}. Export with: reelstudio export {p.id}")
    elif args.cmd == "reject":
        pipeline.reject(p, args.reason)
        print("Rejected.")
    elif args.cmd == "apply":
        import json
        tl = json.loads(Path(args.timeline).read_text(encoding="utf-8"))
        _run_with_progress(pipeline.apply_timeline, p, tl, args.note)
        _print_project(p.reload())
    elif args.cmd == "export":
        _run_with_progress(pipeline.export_final, p)
        print(f"Final: {p.reload().data['final']['path']}  (local file only — nothing is published)")


if __name__ == "__main__":
    main()
