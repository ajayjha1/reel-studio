@echo off
REM ReelStudio — one command to set up (first run) and start: start.bat
cd /d "%~dp0"
where ffmpeg >nul 2>nul || (if not defined FFMPEG_PATH (echo FFmpeg is required: winget install Gyan.FFmpeg  ^(or set FFMPEG_PATH / FFPROBE_PATH^) & exit /b 1))
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3.12 -m venv .venv 2>nul || py -3.11 -m venv .venv 2>nul || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -q --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -q -e ".[dev]"
)
if "%~1"=="" (".venv\Scripts\python.exe" -m orchestration.cli start) else (".venv\Scripts\python.exe" -m orchestration.cli %*)
