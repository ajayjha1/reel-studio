# ReelStudio

Automated Instagram Reels editing studio. Drop in raw footage, choose a style, and ReelStudio
analyzes the footage, plans the edit (rule engine + Claude), and renders a 1080×1920 draft with
beat-synced cuts, transitions, speed ramps, zooms, color grading, animated captions, music, SFX and
loudness normalization. **You review every draft; nothing is exported until you approve, and nothing
is ever published.**

Styles: cinematic · anime · movie · gym · travel · podcast · motivational · talking head · product ad · viral.

## Quick start

| | macOS | Windows |
|---|---|---|
| FFmpeg | `brew install ffmpeg` | `winget install Gyan.FFmpeg` |
| Python | 3.10–3.13 (`brew install python@3.12`) | 3.10–3.13 from python.org (`py` launcher) |
| Start | `./start.sh` | `start.bat` |

The first start creates `.venv` and installs dependencies; the dashboard then opens at http://localhost:8501.
The first transcription downloads the Whisper model (~150 MB for `base`).

## Where your media goes

```
Media/
├── RawFootage/      ← INPUT: put source videos here (auto-analyzed by the folder watcher)
├── Audio/           ← INPUT: music tracks (beats/tempo/drop detected automatically)
├── Assets/          fonts/ sfx/ luts/ music/ overlays/ transitions/
└── Output/
    ├── drafts/      ← preview renders awaiting your approval
    └── final/       ← approved full-quality exports
```
The dashboard's **Media Studio** page shows all of these, with import, preview and "open folder" buttons.

## Workflow
1. **Import**: drop videos into `Media/RawFootage` (or upload them in the dashboard).
2. **Analyze**: runs automatically. It covers metadata, scene cuts, thumbnails, motion, sharpness, exposure, faces, silence, transcript and highlight scores, all written to `Analysis/`.
3. **Generate**: pick a style, duration, aspect ratio and music. The planner builds a JSON timeline and Claude refines it.
4. **Review**: watch the draft and check the QC report (resolution, duration, loudness, black frames).
5. **Revise**: give plain-language instructions such as "faster intro, warmer, no captions". Each revision becomes a new version.
6. **Approve, then export**: the final full-quality MP4 is written to `Media/Output/final`.

## CLI
```bash
reelstudio styles
reelstudio analyze [file] [--force]
reelstudio new --style gym --all --duration 20 --title "NO DAYS OFF" --brief "hook with the deadlift"
reelstudio clips --all --count 5 --duration 45   # top 5 moments of a long podcast, one draft each
reelstudio list | show <id>
reelstudio revise <id> "make it faster and add title: Day 1"
reelstudio apply <id> my_timeline.json      # render a hand-edited timeline
reelstudio approve <id> && reelstudio export <id>
reelstudio watch                             # folder watcher only
```
(`reelstudio` lives in `.venv/bin` or `.venv\Scripts`. `./start.sh <command>` also works.)
Without `--no-review`, `new` opens the draft in your video player and asks approve / revise / reject.

## What's under the hood
- **Faces:** the YuNet DNN detector (OpenCV, downloaded once to `Media/Assets/models/`), with Haar cascades as a fallback.
- **Active speaker:** mouth movement from face landmarks (corrected for head motion, weighted toward in-focus faces looking at camera) during transcript speech. Clips are cut to whoever is talking, with cuts snapped to gaps between words.
- **Letterbox and camera cuts:** baked-in black bars are removed, and angle changes are detected even inside one room.
- **Top clips:** the rule engine proposes moments, and Claude picks the best self-contained ones and writes hook titles.
- **Rendering:** Apple VideoToolbox hardware encoding on macOS (`render.encoder: auto`), libx264 elsewhere.
- **Instagram cover:** every final export gets `<id>_cover.jpg`, made from a clean, sharp frame with a frontal face and the hook title kept off the face and inside the 3:4 grid crop.

## AI (Claude)
- With **Claude Code installed** (`claude` on PATH), ReelStudio calls `claude -p` and needs no API key.
- Otherwise set **`ANTHROPIC_API_KEY`** in your environment to use the Anthropic API with `claude-opus-5-5`.
- With neither, the rule-based planner and a keyword parser for revisions still produce complete edits.
- Configure in `config/settings.yaml` → `ai`. Turn on `describe_scenes` to have Claude look at the thumbnails.

The style rules Claude follows live in `Skills/<style>/SKILL.md` and are mirrored into `.claude/skills` on
start, so they also work as Claude Code skills when you edit in this folder.

## Customizing
- `config/styles.yaml`: pacing, transitions, speed, zoom, grade, captions, music and SFX for each style.
- `config/settings.yaml`: render quality (draft vs final), loudness target (−14 LUFS), analysis thresholds and Whisper model.
- `Media/Assets/sfx/whoosh*.wav`, `impact*.wav`, `riser*.wav`: your own SFX (defaults are synthesized otherwise).
- `Media/Assets/luts/*.cube`: set `grade.lut` in a style to apply a LUT.
- `Media/Assets/fonts/*.ttf`: these take priority for captions.

## Tests
```bash
.venv/bin/python -m pytest -q
```
The tests generate synthetic media in a temporary root and run analysis, planning, rendering, QC and the approval gate.

## Logs
`logs/reelstudio.log`, also shown on the dashboard's System page.
