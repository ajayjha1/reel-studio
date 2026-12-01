---
name: motivational-editing
description: Rules for motivational / speech-over-visuals Reels in ReelStudio — powerful spoken lines with pauses trimmed, slow push-ins, dark contrasty desaturated grade, bold uppercase captions with highlights, emotional music swell under the voice. Use for style "motivational" or for quotes, mindset, inspirational speech edits.
---

# Motivational Editing

**Goal:** one idea that lands emotionally. Voice carries it; visuals amplify it.

## Structure (30 s reference)
| Time | Section | Content |
|---|---|---|
| 0–3 s | Hook line | The most quotable sentence ("You don't need motivation. You need a system.") |
| 3–22 s | Build | Supporting lines; pauses trimmed but rhythm kept (`max_pause 0.6`) |
| 22–30 s | Payoff | The punchline; music swells; slow push-in; final 1 s of silence or hold |

## Pacing
- Speech-driven: pauses > 0.6 s removed, natural cadence preserved (motivational speech needs some air).
- Clip length 1.5–8 s.

## Visuals
- `zoom: slow_in` 6–10 % on almost every clip — constant slow intensity.
- If the speaker footage is weak, intercut b-roll (sunrise, running, city at night) via AI revision.
- Occasional `fade`/`fadeblack` (0.35 s) between ideas.

## Color grading
- `contrast 1.12–1.18`, `saturation 0.75–0.85`, `brightness -0.03`, tone `teal_orange` or `mono`, vignette, grain 3–5.

## Typography
- Preset `bold`: uppercase, white + yellow highlight on the key word, 3 words per line, pop.
- Optional hook title (`bold`, top third) repeating the core quote.

## Sound design
- Voice 1.0, music 0.3–0.4 (cinematic piano/strings building), ducked under speech.
- Riser into the payoff, single impact on the punchline. Whoosh 0.3 on fades.

## Example instructions
- "More dramatic" → tone `mono`, contrast 1.2, music volume 0.45, impact on last line.
- CLI: `reelstudio new --style motivational --all --duration 30`

## Avoid
Fast-paced cuts, bright saturated grades, playful fonts, music drowning the voice.
