---
name: product-ad-editing
description: Rules for product advertisement Reels in ReelStudio — problem/hero hook in 1.5 s, sharp bright product shots, slide and zoom transitions, slow-motion detail reveals, clean bright grade, benefit captions and an end CTA card. Use for style "product_ad" or for e-commerce, UGC ads, launches and brand promos.
---

# Product Ad Editing

**Goal:** stop the scroll, show the product clearly, give one reason to buy, end with a CTA.

## Structure (15 s reference)
| Time | Section | Content |
|---|---|---|
| 0–1.5 s | Hook | Hero shot or the problem ("Tired of tangled cables?") — sharpest, brightest frame |
| 1.5–6 s | Product | Reveal + 2–3 detail shots (texture, buttons, packaging), slow-mo 0.5× on a pour/spin/drop |
| 6–12 s | Benefit / use | Product in use, hands, lifestyle; one benefit per caption |
| 12–15 s | CTA | Logo/product + "Shop now" title (style `cta`), hold 2.5 s |

## Pacing
- `beats_per_cut: 2`, 0.8–2.5 s clips, order `hook`.
- Weights favor sharpness and exposure: a blurry product shot is never acceptable.

## Transitions
- `slideleft`, `smoothup`, `zoomin` (0.2–0.3 s) between feature shots; hard cut into the CTA.

## Speed & camera
- 0.5× slow motion on liquids, fabric, unboxing, spins. `slow_in` push 6–10 % on hero shots.

## Color grading
- Bright and true-to-product: `brightness +0.03`, `contrast 1.08`, `saturation 1.1`, tone `neutral`, sharpen 0.5. Never shift the product's brand colors.

## Typography
- `clean` boxed captions for benefits ("Charges in 15 min"), 3–5 words.
- CTA via the `cta` field (default "Shop now") in `bold`, last 2.5 s, `position 0.45`.

## Sound design
- Upbeat music 0.9; source 0.2 for satisfying sounds (click, pour, zip) — raise these moments to 0.6.
- Whoosh on slides, impact on reveal.

## Example instructions
- "CTA: Get 20% off today" → set the final title text.
- "Show the logo longer" → extend the last clip, title 3 s.
- CLI: `reelstudio new --style product_ad --all --duration 15 --title "Meet AirCase"`

## Avoid
Dark moody grades, unclear first frame, more than one message, captions covering the product.
