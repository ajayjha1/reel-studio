"""Sound effects. Drop your own files in Assets/sfx named whoosh*.wav, impact*.wav, riser*.wav
(any audio extension); otherwise default effects are synthesized once with ffmpeg."""
from __future__ import annotations

import random
from pathlib import Path

from core import ffmpeg
from core.config import path
from ingestion.discover import is_audio

_SYNTH = {
    "whoosh": "anoisesrc=d=0.55:c=pink:a=0.6,highpass=f=400,lowpass=f=5000,"
              "afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.25,volume=1.4",
    "impact": "sine=f=48:d=0.9,volume=2.5,afade=t=out:st=0.05:d=0.85:curve=exp[a];"
              "anoisesrc=d=0.25:c=brown:a=0.8,lowpass=f=900,afade=t=out:d=0.25[b];[a][b]amix=inputs=2:normalize=0",
    "riser": "aevalsrc='0.5*sin(2*PI*(150*t+220*t*t))':d=1.6,afade=t=in:d=1.5:curve=exp,highpass=f=120",
}


def get(kind: str, rng: random.Random | None = None) -> Path:
    d = path("assets") / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    own = sorted(p for p in d.iterdir() if is_audio(p) and p.stem.lower().startswith(kind) and not p.stem.startswith("_"))
    if own:
        return (rng or random).choice(own)
    out = d / f"_default_{kind}.wav"
    if not out.exists():
        if kind not in _SYNTH:
            raise ValueError(f"Unknown sfx type {kind}")
        ffmpeg.run(["-filter_complex", _SYNTH[kind], "-ar", "48000", "-ac", "2", str(out)], desc=f"synth {kind}")
    return out
