"""Full footage analysis -> Analysis/<stem>_<fingerprint>.json (cached by content fingerprint)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

import numpy as np

from analysis import audio, video
from core import log
from core.config import path, rel, resolve, settings
from ingestion.discover import find_videos, fingerprint, metadata
from transcription.whisper import transcribe

logger = log.get("analysis")

Progress = Callable[[float, str], None]


def analysis_path(file: Path) -> Path:
    return path("analysis") / f"{file.stem}_{fingerprint(file)}.json"


def load(file: Path | str) -> dict | None:
    p = analysis_path(resolve(str(file)))
    return json.loads(p.read_text()) if p.exists() else None


def analyze_file(file: Path, force: bool = False, progress: Progress | None = None) -> dict:
    file = resolve(str(file))
    out = analysis_path(file)
    if out.exists() and not force:
        return json.loads(out.read_text())
    report = progress or (lambda p, m: None)
    t0 = time.time()
    work = out.with_suffix("")  # per-file folder for thumbnails/transcript
    work.mkdir(parents=True, exist_ok=True)

    report(0.02, "metadata")
    meta = metadata(file)
    logger.info("Analyzing %s (%.1fs %dx%d)", file.name, meta["duration"], meta["width"], meta["height"])

    report(0.04, "letterbox & camera cuts")
    active, cam_cuts = video.probe_picture(file)
    meta["active_area"] = active
    if active:
        logger.info("Letterbox/pillarbox detected, active picture %dx%d+%d+%d",
                    active["w"], active["h"], active["x"], active["y"])

    report(0.05, "audio")
    energy = audio.energy_envelope(file) if meta["has_audio"] else []
    silence = audio.silences(file, meta["duration"]) if meta["has_audio"] else []

    report(0.10, "transcription")
    transcript = None
    if meta["has_audio"] and energy and max(energy) > 0.2:
        transcript = transcribe(file, work / "transcript.json")
    speech_spans = [(s["start"], s["end"]) for s in (transcript or {}).get("segments", [])]

    report(0.40, "visual analysis")
    word_spans = [(w["start"], w["end"]) for seg in (transcript or {}).get("segments", []) for w in seg["words"]]
    samples = video.sample_frames(file, meta, lambda p: report(0.40 + 0.45 * p, "visual analysis"),
                                  speech_spans=word_spans or speech_spans, scene_cuts=cam_cuts)
    if not samples:
        raise RuntimeError(f"Could not decode frames from {file.name}")

    report(0.86, "scenes & thumbnails")
    scenes = video.detect_scenes(samples, meta["duration"], cam_cuts)
    video.thumbnails(file, scenes, work / "thumbs")
    for sc in scenes:
        if "thumb" in sc:
            sc["thumb"] = rel(Path(sc["thumb"]))
    wins = video.windows(samples, meta["duration"], energy, audio.ENERGY_HOP, speech_spans)

    # Generic highlight score (style-neutral); styles re-weight these features in the planner.
    for w in wins:
        w["score"] = round(0.3 * w["motion"] + 0.25 * w["sharpness"] + 0.15 * w["exposure"]
                           + 0.15 * w["faces"] + 0.15 * max(w["audio"], w["speech"]), 4)
    highlights = sorted(wins, key=lambda w: -w["score"])[: max(3, len(wins) // 5)]

    speech_ratio = sum(e - s for s, e in speech_spans) / max(meta["duration"], 1e-6)
    result = {
        "version": 1,
        "file": rel(file),
        "fingerprint": fingerprint(file),
        "analyzed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "metadata": meta,
        "summary": {
            "scenes": len(scenes),
            "avg_scene_len": round(meta["duration"] / max(1, len(scenes)), 2),
            "speech_ratio": round(min(1.0, speech_ratio), 3),
            "avg_motion": round(float(np.mean([s["motion"] for s in samples])), 4),
            "face_ratio": round(float(np.mean([s["faces"] > 0 for s in samples])), 3),
            "avg_brightness": round(float(np.mean([s["brightness"] for s in samples])), 3),
            "content_type": _content_type(speech_ratio, samples),
        },
        "scenes": scenes,
        "windows": wins,
        "highlights": [{"start": h["start"], "end": h["end"], "score": h["score"]} for h in highlights],
        # per-sample subject position [t, fx, fy, kind] used for auto-reframing
        # kind: 3 = active speaker, 1 = face (largest), 2 = motion centroid, 0 = nothing found
        "focus_track": [[s["t"], round(s["speaker"][0], 3), round(s["speaker"][1], 3), 3] if s.get("speaker") else
                        [s["t"], round(s["fx"], 3), round(s["fy"], 3), 1 if s["faces"] else (2 if s.get("moving") else 0)]
                        for s in samples],
        "silences": silence,
        "transcript": transcript,
        "energy_hop": audio.ENERGY_HOP,
        "energy": energy,
    }
    if settings()["ai"].get("describe_scenes") and settings()["ai"].get("enabled"):
        report(0.95, "AI scene descriptions")
        from editing import ai
        ai.describe_scenes(result)
    out.write_text(json.dumps(result, ensure_ascii=False))
    logger.info("Analysis done for %s in %.1fs -> %s", file.name, time.time() - t0, rel(out))
    report(1.0, "done")
    return result


def _content_type(speech_ratio: float, samples: list[dict]) -> str:
    faces = np.mean([s["faces"] > 0 for s in samples])
    motion = np.mean([s["motion"] for s in samples])
    if speech_ratio > 0.5 and faces > 0.4:
        return "talking"
    if speech_ratio > 0.5:
        return "speech"
    if motion > 0.06:
        return "action"
    return "broll"


def analyze_all(force: bool = False, progress: Progress | None = None) -> list[dict]:
    files = find_videos()
    results = []
    for i, f in enumerate(files):
        sub = (lambda p, m, i=i: progress((i + p) / len(files), f"{f.name}: {m}")) if progress else None
        try:
            results.append(analyze_file(f, force=force, progress=sub))
        except Exception as e:  # one bad file must not stop the batch
            logger.exception("Analysis failed for %s: %s", f.name, e)
    return results
