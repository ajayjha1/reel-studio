#!/usr/bin/env bash
# ReelStudio — one command to set up (first run) and start: ./start.sh
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "FFmpeg is required. macOS: brew install ffmpeg   (or set FFMPEG_PATH / FFPROBE_PATH)"; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  PY=""
  for c in python3.12 python3.11 python3.13 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(not ((3,10) <= sys.version_info[:2] < (3,14)))'; then PY="$c"; break; fi
  done
  [ -z "$PY" ] && { echo "Python 3.10–3.13 is required"; exit 1; }
  echo "Creating virtual environment with $PY ..."
  "$PY" -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -e ".[dev]"
fi
exec .venv/bin/python -m orchestration.cli "${@:-start}"
