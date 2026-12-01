---
name: footage-analysis
description: Analyze raw footage for ReelStudio — run the analyzer, read Analysis/*.json (scenes, highlight windows, transcript, silences, energy, music beats) and judge which moments are usable for an Instagram Reel. Use before planning any edit or when asked "what's in this footage".
---

# Footage Analysis

## Run it
```bash
reelstudio analyze                       # every video in Media/RawFootage (cached by content fingerprint)
reelstudio analyze Media/RawFootage/clip.mp4 --force
```
Output: `Analysis/<stem>_<fingerprint>.json` plus `Analysis/<stem>_<fingerprint>/thumbs/scene_NNN.jpg` and `transcript.json`.
Music: `Analysis/music/<track>_<fp>.json` (tempo, beats, downbeats, drop) — created when a track is first used.

## What the JSON means
| Field | Meaning | How to use it |
|---|---|---|
| `metadata` | duration, display width/height (rotation applied), fps, has_audio | Vertical sources need no crop; 4K/60fps sources are best for slow motion |
| `scenes[]` | shot boundaries from HSV-histogram distance (`scene_threshold` 0.45) | Never let a clip straddle a scene cut by accident |
| `scenes[].motion` | mean frame difference 0..1 (0.02 static, 0.08+ very busy) | High motion → action beats, slow-mo candidates |
| `scenes[].faces` | share of samples with a frontal face | Talking/podcast focus, reframing target |
| `windows[]` | 2 s windows, features normalized 0..1 per file: motion, sharpness, exposure, faces, audio, speech, fx/fy focus point | Styles weight these to score moments |
| `highlights[]` | top 20 % windows by style-neutral score | Quick list of the best moments |
| `silences[]` | ffmpeg silencedetect (-35 dB, ≥0.35 s) | Jump-cut points, dead air |
| `transcript` | faster-whisper segments with word timestamps | Captions, hooks, speech-driven edits |
| `energy` | loudness envelope per 0.1 s, 0..1 | Find laughs, shouts, drops |
| `summary.content_type` | talking / speech / action / broll | Suggest a style |

## Judging footage (rules of thumb)
- **Sharpness** is log-Laplacian; anything in the bottom 20 % of a file is likely blur or a focus hunt — avoid unless motion blur is intended.
- **Exposure** < 0.3 means very dark or blown out — avoid for hooks.
- A face present in > 60 % of samples plus speech > 50 % = talking head → podcast / talking_head / motivational styles.
- Motion > 0.6 (normalized) with high sharpness = best action beats (gym, anime, viral).
- Long static scenes (> 8 s, motion < 0.1) are b-roll — use 1.5–3 s slices.
- Speech with energy spikes near `?`/`!` lines = hook candidates.

## Style suggestion
| content_type | Suggested styles |
|---|---|
| talking | talking_head, podcast, motivational |
| speech (no face) | podcast with blur_fill reframe, motivational over b-roll |
| action | gym, viral, anime |
| broll | cinematic, travel, product_ad, movie |

## AI scene descriptions (optional)
Set `ai.describe_scenes: true` in `config/settings.yaml`; Claude then views thumbnails and adds `description`, `tags`, `quality` to each scene, which the planner prompt includes.
