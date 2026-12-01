"""Tests run against an isolated temporary ReelStudio root with synthetic media.
Never touches the real Media/ folder. AI and transcription are disabled for speed/determinism."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
ROOT = Path(tempfile.mkdtemp(prefix="reelstudio_test_"))
shutil.copytree(REPO / "config", ROOT / "config")
cfg = yaml.safe_load((ROOT / "config/settings.yaml").read_text())
cfg["ai"]["enabled"] = False
cfg["transcription"]["enabled"] = False
(ROOT / "config/settings.yaml").write_text(yaml.safe_dump(cfg))
_model = REPO / "Media/Assets/models/face_detection_yunet_2023mar.onnx"
if _model.exists():  # reuse the downloaded YuNet model instead of downloading per test run
    (ROOT / "Media/Assets/models").mkdir(parents=True, exist_ok=True)
    shutil.copy2(_model, ROOT / "Media/Assets/models" / _model.name)
os.environ["REELSTUDIO_ROOT"] = str(ROOT)  # must be set before any src import


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def media():
    raw = ROOT / "Media/RawFootage"
    aud = ROOT / "Media/Audio"
    raw.mkdir(parents=True, exist_ok=True)
    aud.mkdir(parents=True, exist_ok=True)
    a = raw / "action.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30",
        "-f", "lavfi", "-i", "sine=f=330:d=6", "-filter_complex",
        "[1:v]trim=0:3,setpts=PTS-STARTPTS[b];[0:v][b]concat=n=2:v=1,format=yuv420p[v]",
        "-map", "[v]", "-map", "2:a", "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(a))
    v = raw / "vertical_noaudio.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=s=360x640:r=30:d=4", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", str(v))
    m = aud / "beat.wav"
    _ff("-f", "lavfi", "-i", "aevalsrc='0.8*sin(2*PI*55*t)*exp(-25*mod(t,0.5))':d=20:s=22050", str(m))
    return {"action": a, "vertical": v, "music": m, "root": ROOT}
