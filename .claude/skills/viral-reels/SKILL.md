---
name: viral-reels
description: Rules for fast-paced viral Instagram Reels in ReelStudio — sub-1.5-second hook, cut on every beat, pattern interrupts every 2–3 s, punch zooms and flash/zoom transitions, vivid grade, big bold captions, loop-friendly ending. Use for style "viral" or when asked for trending, high-retention, fast-paced or TikTok-style edits.
---

# Viral Fast-Paced Reels

**Goal:** retention. The viewer should never have a reason to swipe.

## Retention rules
1. **Hook in < 1.5 s** — the most surprising/visual moment first (order `hook`). Optional text hook ("Wait for it…", "POV:", "I tried X for 30 days").
2. **Pattern interrupt every 2–3 s** — a zoom, flash, speed change, new angle or caption style change.
3. **Cut on every beat** (`beats_per_cut: 1`), 0.4–1.6 s clips; faster after the drop.
4. **Payoff before 80 % of the runtime**, then a short outro.
5. **Loop:** the last shot should flow into the first (similar framing or motion) so replays feel seamless.

## Transitions
- Mostly hard cuts. Accents (40 %): `zoomin`, `fadewhite` flash, `slideup`, `slideleft` (≤ 0.15 s).

## Speed & camera
- `zoom: punch` 12–16 % on ~half the clips, alternating.
- Speed ramps on the most kinetic moment; 0.5× slow-mo for the payoff.

## Color grading
- `saturation 1.15–1.25`, `contrast 1.1–1.15`, tone `vivid`, sharpen 0.5–0.7. Punchy, phone-screen friendly.

## Typography
- Preset `bold`: huge Impact/Arial Black uppercase, white with yellow active-word highlight, thick stroke, 2–3 words, pop animation, position ~0.68 (clear of Instagram's bottom UI and right-side buttons).
- Keep captions inside the central 80 % width.

## Sound design
- Trending-style track at 1.0; start at the drop for the hook when possible (planner does this for `hook` order).
- Whoosh on every non-cut transition, impact on the drop, riser before it. SFX 0.5.
- Source audio 0.3 (reactions/laughs can go up to 0.8 on the payoff).

## Example instructions
- "Hook harder" → put the highest-motion clip first with punch 0.16 and a flash into clip 2.
- "Add text hook: wait for the end" → title 0–1.8 s, preset `bold`, position 0.3.
- CLI: `reelstudio new --style viral --all --duration 15 --title "WAIT FOR IT"`

## Avoid
Slow intros, logos at the start, dissolves, clips longer than 2 s, text in the bottom 15 % of the frame.
