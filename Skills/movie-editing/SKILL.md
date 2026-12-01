---
name: movie-editing
description: Rules for movie / trailer-style edits in ReelStudio — three-act trailer structure, dialogue hooks, fades to black between acts, rising cut rate, teal-orange grade with letterbox, serif title cards, booms and risers. Use for style "movie" or for trailer, recap, or scene-compilation edits.
---

# Movie / Trailer Editing

**Goal:** tell a micro-story with escalation: setup → conflict → climax → title.

## Structure (45 s reference)
| Time | Act | Content |
|---|---|---|
| 0–4 s | Hook | Intriguing line of dialogue or striking image; black before it |
| 4–15 s | Act 1 – setup | Calm shots 2.5–4 s; world and character |
| 15–30 s | Act 2 – conflict | Cuts tighten to 1.5–2 s; tension lines of dialogue |
| 30–40 s | Act 3 – climax | 0.5–1 s cuts on every beat, impacts, flashes to black |
| 40–45 s | Title | Fade to black, title card (`cinematic_title`), final sting |

## Pacing
- `beats_per_cut: 2`, accelerating: the planner halves it after the music drop.
- Insert `fadeblack` (0.4–0.6 s) between acts — the classic trailer "breath".

## Dialogue
- Keep source audio 0.35+ so lines read; music ducks automatically under speech.
- Pick lines with questions, stakes or reveals (the transcript is in the analysis).

## Grade & framing
- tone `teal_orange`, `contrast 1.12`, `saturation 0.9`, `bars 0.08–0.1`, vignette, grain 3–5.

## Typography
- `cinematic_title` for title cards (2–3 s, centered, `position 0.45`), all caps, tracked.
- Optional act cards ("THIS SUMMER") on black between acts.

## Sound design
- Riser into the climax, impact (boom) on each act transition and the title, whooshes on fast cuts.
- End on a hard sting or silence after the title.

## Example instructions
- "Add a title at the end: THE LONG ROAD" → title from duration-3 to duration, preset `cinematic_title`, position 0.45.
- CLI: `reelstudio new --style movie --all --duration 45 --title "THE LONG ROAD"`

## Avoid
Slides/wipes, bright saturated grade, karaoke captions, flat pacing.
