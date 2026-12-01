---
name: talking-head-editing
description: Rules for talking-head creator videos in ReelStudio — tight jump cuts removing every pause, alternating punch-ins, face-locked vertical framing, bold karaoke captions, warm clean grade, near-silent music bed. Use for style "talking_head" or for educational, explainer, opinion and creator-to-camera videos.
---

# Talking-Head Editing

**Goal:** maximum information density with zero dead air, while staying watchable.

## Structure
| Time | Section | Content |
|---|---|---|
| 0–2 s | Hook | Promise or problem ("3 mistakes killing your reach") — punch-in |
| body | Points | One point per 5–10 s; each new point starts with a punch zoom change |
| end | CTA / payoff | Summary line or "follow for part 2" |

## Pacing
- `max_pause: 0.35` — remove virtually all breaths and pauses (classic creator jump-cut style).
- Retakes: when the speaker repeats a sentence, keep the last take (remove earlier one in revision).
- Speed stays 1.0×. (If asked "speed it up", 1.1× is the max before voices sound off.)

## Framing
- Crop centered on the face; eyes around the upper third (`fy` ≈ 0.35–0.45).
- Alternate `punch` 10 % / no punch on consecutive cuts to hide jump cuts.

## Captions
- Preset `bold` (or `clean` for corporate/educational), 3 words, highlight active word, position 0.68–0.72.

## Grade
- tone `warm`, `contrast 1.04`, `saturation 1.06`, sharpen 0.3 — flattering skin, no heavy look.

## Sound design
- Voice 1.0, music 0.08–0.12 ducked. Optional soft whoosh on a topic change only.

## Example instructions
- "Cut the part where I stumble at 0:14" → remove/trim the clip containing that source time.
- "Less zoom" → zoom probability lower or amount 0.06.
- CLI: `reelstudio new --style talking_head --sources Media/RawFootage/me.mov --duration 40`

## Avoid
Transitions, slow motion, music louder than -20 dB under voice, captions over the mouth.
