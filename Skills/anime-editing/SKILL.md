---
name: anime-editing
description: Rules for anime / AMV-style edits in ReelStudio — every-beat cuts, white flashes, impact punch-zooms, speed ramps on action, hyper-saturated sharp grade, bold stroked typography, impact-heavy sound design. Use for style "anime" or when asked for AMV, edit-audio, or high-energy stylized cuts.
---

# Anime / AMV Editing

**Goal:** synchronize visual impact with the music so tightly it feels choreographed.

## Structure (20 s reference)
| Time | Section | Content |
|---|---|---|
| 0–2 s | Cold open | Single strongest frame/moment, punch zoom, flash in |
| 2–8 s | Build | Cuts every 2 beats, character close-ups, rising energy |
| 8 s / drop | Drop | Impact SFX + white flash + fastest cuts (every beat, 0.3–0.5 s) |
| last 3 s | Outro | Hero shot in slow motion 0.4×, hold the final frame |

## Pacing
- `beats_per_cut: 1` (after the drop the planner halves it automatically).
- Clip length 0.4–2 s; 0.3 s is acceptable for flash sequences.
- Order by score: the most intense moments first, the second best saved for the end.

## Transitions
- Mostly hard cuts on the beat. Accents: `fadewhite` 0.1–0.15 s (flash), `zoomin`, `slideleft`, `pixelize`.
- Flash on every snare/drop hit, not on every cut — 1 in 3 max.

## Speed & camera
- Speed ramps (1.0 → 0.4 → 1.0) on attacks, swings, jumps. 30 % of clips.
- `zoom: punch` 12–18 % on impact frames; alternate punched and un-punched shots.

## Color grading
- `saturation 1.3–1.45`, `contrast 1.12–1.2`, tone `vivid`, `sharpen 0.6–1.0`, no grain, no vignette.

## Typography
- Preset `anime`: heavy sans, white with thick dark-purple stroke, pink highlight, 1–2 words per caption, pop animation.
- Lyrics or a 1–3 word title (e.g. character name) on the drop.

## Sound design
- Music volume 1.0, source audio 0 (only keep a voice line if it is iconic — then duck the music).
- Impact on the drop, riser into it, whooshes on slides. SFX volume 0.4–0.5.

## Example instructions
- "More flashes" → change ~30 % of transitions to `fadewhite` duration 0.12.
- "Sync harder" → `beats_per_cut: 1`, clip.min 0.3.
- CLI: `reelstudio new --style anime --all --duration 20`

## Avoid
Long dissolves, desaturated grades, slow openings, captions longer than 2 words.
