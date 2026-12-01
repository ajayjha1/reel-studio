"""Speech transcription with faster-whisper (word timestamps).

Runs in a subprocess: faster-whisper bundles PyAV, whose libav dylibs clash with OpenCV's in one
process, and isolating it also contains model memory / crashes.
CLI: python -m transcription.whisper <media> <out.json> [model]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from core import log
from core.config import ROOT, settings

logger = log.get("transcription")


def transcribe(media: Path, out_json: Path, timeout: int = 3600) -> dict | None:
    cfg = settings()["transcription"]
    if not cfg.get("enabled", True):
        return None
    if out_json.exists():
        return json.loads(out_json.read_text())
    cmd = [sys.executable, "-m", "transcription.whisper", str(media), str(out_json), cfg.get("model", "base")]
    env = {**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")}
    logger.info("Transcribing %s (model=%s)", media.name, cfg.get("model"))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    if proc.returncode != 0 or not out_json.exists():
        logger.warning("Transcription failed for %s: %s", media.name, proc.stderr.strip()[-800:])
        return None
    return json.loads(out_json.read_text())


def _run(media: str, out: str, model_name: str) -> None:
    from faster_whisper import WhisperModel

    from analysis.audio import decode_mono

    cfg = settings()["transcription"]
    model = WhisperModel(model_name, device="cpu", compute_type=cfg.get("compute_type", "int8"))
    # Decode with ffmpeg ourselves: works for every container and avoids PyAV version quirks.
    samples = decode_mono(Path(media), 16000)
    segments, info = model.transcribe(samples, word_timestamps=True, vad_filter=True,
                                      language=cfg.get("language") or None)
    result = {"language": info.language, "duration": round(info.duration, 3), "segments": []}
    for seg in segments:
        result["segments"].append({
            "start": round(seg.start, 3), "end": round(seg.end, 3), "text": seg.text.strip(),
            "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "text": w.word.strip(),
                       "p": round(w.probability, 3)} for w in (seg.words or []) if w.word.strip()],
        })
    Path(out).write_text(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    _run(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "base")
