---
name: podcast-editing
description: Rules for podcast clips in ReelStudio — find the single best self-contained 30–60 s moment from the transcript, open on the hook line, remove pauses with jump cuts, face-centered vertical reframing, alternating punch-ins, word-by-word highlighted captions, quiet music bed. Use for style "podcast" or for interview, conversation and long-form-to-short clipping.
---

# Podcast Clip Editing

**Goal:** a clip that makes sense without context and hooks in the first sentence.

## Choosing the moment (transcript-driven)
1. Read the transcript segments (with timestamps) in the analysis.
2. Find a self-contained idea: claim → reason/story → payoff. 30–60 s.
3. The **first sentence must hook**: a bold claim, a question, a number, a contrarian take ("Nobody talks about…", "The biggest mistake…").
4. If the best line is mid-answer, start the clip on it and cut the windup.
5. End on the payoff or punchline — never mid-sentence.
The planner scores segments by loudness, words/second and hook words, and picks the best contiguous run near the target duration.

## Pacing
- Remove every pause > 0.45 s (`max_pause`) with jump cuts; pad 80 ms around words.
- Cut filler ("um", "you know", false starts) when you revise manually.
- Keep the natural speed (1.0×). Never slow speech.

## Framing
- `reframe: crop` centered on the detected face (`fx/fy` from analysis).
- Two-person wide shots: crop on the active speaker per clip, or use `blur_fill` to show both.
- Alternate `punch` zoom (8–12 %) every other cut — simulates a 2-camera edit and hides jump cuts.

## Transitions
- Hard cuts only. No transitions in dialogue.

## Captions (critical — 80 % watch muted)
- Preset `podcast`: heavy sans, uppercase, white + green highlight on the spoken word, 3–4 words per line, pop animation, position 0.70 (above the platform UI, below the face).
- Captions follow word timestamps exactly; the active word is highlighted.

## Grade
- Neutral, slightly lifted: `contrast 1.05`, `saturation 1.05`, sharpen 0.3. Skin tones must stay natural.

## Sound design
- Source audio 1.0 (voice is everything). Music bed 0.1–0.15, ducked under speech automatically.
- No whooshes. Final loudness normalized to −14 LUFS.

## Example instructions
- "Start with the line about money" → set the first clip's `src_in` to that sentence; drop earlier clips.
- "Make it 45 seconds" → duration 45.
- CLI: `reelstudio new --style podcast --sources Media/RawFootage/ep12.mp4 --duration 45`

## Avoid
Starting with "So…", "Yeah, I think…", greetings; music louder than voice; captions covering faces.
