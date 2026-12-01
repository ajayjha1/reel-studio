---
name: cinematic-editing
description: Rules for cinematic Instagram Reels in ReelStudio — slow, deliberate pacing on downbeats, dissolves and fades to black, gentle push-ins, teal-orange grade with letterbox bars and grain, minimal serif typography, music-led sound design. Use for style "cinematic" or when asked for a filmic / moody / aesthetic edit.
---

# Cinematic Editing

**Goal:** make ordinary footage feel like a film. Restraint beats energy.

## Structure (30 s reference)
| Time | Section | Content |
|---|---|---|
| 0–3 s | Establish | Widest, most beautiful shot; slow push-in; optional title in `cinematic_title` |
| 3–20 s | Journey | Alternate wide → medium → detail; one idea per shot |
| 20–26 s | Peak | Best motion moment, slow motion 0.5×, on the music swell |
| 26–30 s | Resolve | Calm closing shot, fade to black with the music tail |

## Pacing
- Cut on **downbeats**: `beats_per_cut: 4` (one bar). At 90–110 BPM this is 2.2–2.7 s per shot.
- Clip length 2–5 s. Never under 1.5 s except for a single deliberate rhythm hit.
- Let shots breathe after a motion peak; follow fast moments with stillness.

## Transitions
- 60 % hard cuts, the rest `fade`, `dissolve` (0.5–0.8 s) or `fadeblack` between sequences.
- No slides, wipes, pixelize or zoom transitions — they break the film illusion.
- Use `fadeblack` for time jumps and the ending.

## Speed & camera
- Slow motion 0.5× only on footage with real motion (motion > 0.5) and ideally 50/60 fps sources.
- Speed ramps sparingly (≤ 1 per reel): 1.0 → 0.4 → 1.0 into the music swell.
- `zoom: slow_in` 4–8 % on most shots (fake dolly push). Use `slow_out` on the final shot.

## Color grading (ffmpeg values in styles.yaml)
- `contrast 1.05–1.12`, `saturation 0.82–0.92`, `gamma 0.96–1.0`, `brightness -0.02`
- tone `teal_orange` (cool shadows, warm highlights) or `faded` for nostalgic edits
- `vignette: true`, `grain: 4–6`, `bars: 0.06–0.09` (letterbox top/bottom)
- Optional LUT: put a `.cube` in `Media/Assets/luts/` and set `grade.lut`.

## Typography
- Preset `cinematic_title` (serif, tracked caps, warm white, no stroke) for titles; `minimal` for any captions.
- At most one title, 2–3 s, upper third (`position: 0.3`), fading in.
- No emoji, no highlighted words, no bold sans.

## Sound design
- Music leads (volume 0.9). Source audio at 0.1–0.2 for ambience (wind, waves, footsteps).
- Whoosh only on dissolves into a new sequence (quiet: 0.3). Low impact on the music drop.
- Fade the music out over the last 1.5–2 s; finish on silence or a held note.

## Example instructions
- "Make it moodier" → grade tone `teal_orange`, brightness −0.05, more grain.
- "Add a title: Lisbon, 2026" → `titles: [{start:0.5,end:3,text:"Lisbon, 2026",preset:"cinematic_title",position:0.3}]`.
- CLI: `reelstudio new --style cinematic --all --duration 30 --title "Golden Hour"`

## Avoid
Fast cuts under 1 s, flash transitions, heavy captions, saturated colors, punch zooms.
