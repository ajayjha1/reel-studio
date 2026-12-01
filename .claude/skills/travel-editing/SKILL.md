---
name: travel-editing
description: Rules for travel Reels in ReelStudio — chronological journey, smooth directional transitions (smoothleft/up), beat-synced 1–3.5 s shots, warm vivid golden-hour grade, clean boxed captions with place names, ambient sound under music. Use for style "travel" or for vacation, city, nature and vlog montages.
---

# Travel Editing

**Goal:** transport the viewer. Sense of place, movement and light.

## Structure (30 s reference)
| Time | Section | Content |
|---|---|---|
| 0–2 s | Hook | Most breathtaking view or a POV moment ("POV: you finally made it to …") |
| 2–8 s | Arrival | Transit shots (plane window, train, walking) — chronological |
| 8–24 s | Places | Wide establishing → detail → people/food → wide; group by location |
| 24–30 s | Sunset / end | Golden-hour or night shot, slow push-in, music fade |

## Pacing
- `beats_per_cut: 2`, clips 1–3.5 s, order `chronological` (tells the trip as it happened).
- Match motion direction across cuts (pan right → pan right) — combine with `smoothleft`/`smoothright`.

## Transitions
- ~55 %: `smoothleft`, `smoothup`, `fade`, occasional `zoomin` (0.3–0.45 s). Rest hard cuts.
- Whip-pan footage + `smoothleft` = classic travel whip transition.

## Speed & camera
- Slow motion 0.6× on water, birds, hair in wind, crowds. Hyperlapse/timelapse sources stay at 1×.
- `zoom: slow_in` 5–7 % on landscapes.

## Color grading
- `saturation 1.12–1.22`, `contrast 1.05`, `brightness +0.02`, tone `warm` (golden hour); `cool` for snow/mountains.
- No vignette, no grain, light sharpen 0.3.

## Typography
- Preset `clean` (sans, semi-transparent box, slide-in). Place names as titles: "Kyoto, Japan" 2 s each.
- Lowercase/sentence case, never shouting.

## Sound design
- Music 0.95 (indie/chill house), source audio 0.15 (waves, streets) — raise to 0.4 for a signature ambient moment.
- Soft whoosh 0.3 on smooth transitions. No impacts.

## Example instructions
- "Label the places" → titles per location sequence, preset `clean`, position 0.82.
- CLI: `reelstudio new --style travel --all --duration 30 --music Media/Audio/summer.mp3`

## Avoid
Aggressive flashes, heavy contrast, impact SFX, random (non-chronological) ordering.
