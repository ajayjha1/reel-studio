# ReelStudio — guide for Claude Code

AI-assisted Instagram Reels editor: FFmpeg renders, OpenCV analyzes, faster-whisper transcribes,
Claude makes editing decisions on a JSON timeline. Python package lives in `src/` (installed editable in `.venv`).

## Hard rules
- **Never publish or upload anything.** Output is local MP4 files only.
- **Final export only after explicit user approval** (`pipeline.export_final` enforces this — don't bypass it).
- **Never delete or overwrite user media** in `Media/RawFootage` or `Media/Audio`. Imports add a suffix instead of overwriting.
- No API keys in code or config. Credentials come from env (`ANTHROPIC_API_KEY`) or the Claude Code login.
- Keep paths portable (`core.config.path()/rel()/resolve()`); no machine-specific paths. Must run on macOS and Windows.

## Layout
```
Media/RawFootage   input video        Media/Audio        input music
Media/Assets       fonts, sfx, luts   Media/Output/{drafts,final}
Analysis/          per-file analysis JSON + thumbs + transcript (cache, safe to delete)
Projects/<id>/     project.json (state + history) and timeline_vN.json per version
Skills/<style>/SKILL.md   editing rules per style (synced to .claude/skills on start)
config/settings.yaml      paths, render quality, analysis thresholds, AI backend
config/styles.yaml        numeric style rules the planner uses (keep in sync with the skills)
src/core          config, logging, ffmpeg discovery/runner
src/ingestion     discovery, import, metadata
src/analysis      OpenCV visual analysis, audio/silence/beats, orchestration (analyze.py)
src/transcription faster-whisper (runs in a subprocess)
src/editing       timeline schema/normalize, rule planner, Claude refine/revise, offline rules
src/rendering     FFmpeg renderer, Pillow caption layer, SFX
src/quality_control  QC checks (resolution, duration, loudness, black frames)
src/orchestration project state, pipeline (approval gate), jobs, watcher, CLI, launcher
src/interface     Streamlit dashboard
```

## Commands
```bash
./start.sh                      # (start.bat on Windows) dashboard + watcher, sets up .venv on first run
.venv/bin/reelstudio analyze    # analyze Media/RawFootage
.venv/bin/reelstudio new --style viral --all --duration 15 [--brief ..] [--title ..] [--no-ai]
.venv/bin/reelstudio clips --all --count 5 --duration 45   # top moments of long recordings
.venv/bin/reelstudio revise <id> "faster, warmer, no captions"
.venv/bin/reelstudio apply <id> edited_timeline.json   # render a timeline you edited as a new version
.venv/bin/reelstudio approve <id> && .venv/bin/reelstudio export <id>
.venv/bin/python -m pytest -q   # tests use a temp root, never the real Media folder
```

## Editing a reel as Claude
1. Read the analysis (`Analysis/*.json`; see Skills/footage-analysis) and the style skill.
2. Copy `Projects/<id>/timeline_vN.json`, edit `clips` (order, `src_in`, `length`, `speed`, `transition`,
   `zoom`, `reframe`), `titles`, `grade`, `captions.enabled/preset`, `music.start/volume`.
   Derived fields (`start`, `src_out`, `render_duration`, caption items, auto SFX) are recomputed by
   `editing.timeline.normalize` — don't hand-maintain them.
3. `reelstudio apply <id> file.json --note "what changed"` → new version + draft + QC.
4. Ask the user to review. Only export after they approve.

## Conventions
- Clip timing: clip i owns `[start, start+length)`; a transition into clip i+1 extends clip i by
  `transition.duration` so cuts stay on the beat. Speed ramps = consecutive clips joined by `cut`.
- Captions are drawn with Pillow (works with any FFmpeg build — Homebrew's lacks libass/drawtext).
- Reframing: `reframe.auto=true` (default) follows `focus_track` in the analysis
  (kind 3 = active speaker, 1 = face, 2 = motion). Set auto=false + fx/fy only to force a framing.
- Analysis JSON is cached by content fingerprint; delete `Analysis/<file>_<fp>.json` to re-analyze
  (the transcript in the sibling folder is reused).
- Every step logs to `logs/reelstudio.log`.
