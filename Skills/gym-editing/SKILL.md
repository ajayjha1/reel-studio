---
name: gym-editing
description: Rules for gym and fitness Reels in ReelStudio — hook with the hardest rep, beat-synced cuts, speed ramps on lifts, punch zooms on lockout, cool high-contrast grade, bold uppercase captions, impact SFX. Use for style "gym" or for workout, sports, transformation and training edits.
---

# Gym / Fitness Editing

**Goal:** make effort look powerful. Every cut should feel like a rep.

## Structure (20 s reference)
| Time | Section | Content |
|---|---|---|
| 0–1.5 s | Hook | Heaviest/most explosive rep (order: `hook`), punch zoom, text hook ("DAY 1 vs DAY 365") |
| 1.5–15 s | Sets | Cuts every 2 beats; alternate wide (full body) and detail (grip, face, chalk, plates) |
| drop | Peak | Speed ramp on the main lift: 1.0 → 0.45 → 1.0, impact SFX at lockout |
| last 2–3 s | Outro | Hero pose / rack the bar, slight slow motion, CTA or motto |

## Pacing
- `beats_per_cut: 2`, clips 0.6–2.5 s. After the drop cuts tighten automatically.
- Cut at the top or bottom of a rep, never mid-movement unless it is a speed ramp.

## Transitions
- 65 % hard cuts. Accents: `fadewhite` flash (0.1 s) on PRs, `zoomin` (0.12 s) into the peak.

## Speed & camera
- Ramps on concentric phase: normal approach → 0.4–0.5× through the hardest part → normal lockout.
- `zoom: punch` 10–15 % on impact moments (bar hits lockout, foot lands).

## Color grading
- `contrast 1.18–1.25`, `saturation 0.9–1.0`, tone `cool` (steel/blue gym look), `sharpen 0.5–0.7`, vignette, grain 2–4.
- For outdoor/sunny training use tone `warm` instead.

## Typography
- Preset `bold` (Impact/Arial Black, white + yellow highlight, black stroke, 2–3 words, pop).
- Short hooks: "NO DAYS OFF", "225 → 315", "WATCH THE LAST REP".

## Sound design
- Music 1.0 (phonk/trap/hard EDM), source audio 0.1 for clanks and breathing.
- Impact on drop and on PR lockout; whoosh on flash transitions.

## Example instructions
- "Hook with the deadlift" → move the deadlift clip to index 0, punch zoom 0.15.
- "Add title: DAY 1 vs DAY 365" → hook title, preset `bold`, 0–2 s, position 0.3.
- CLI: `reelstudio new --style gym --all --duration 20 --title "NO DAYS OFF"`

## Avoid
Dissolves, warm pastel grades, long static shots, captions over the lifter's face (keep position ≥ 0.65).
