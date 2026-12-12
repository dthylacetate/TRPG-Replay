@echo off
chcp 65001 >nul
cd /d "%~dp0\.."
set "PATH=%CD%\bin;%PATH%"

echo ================================================
echo   TRPG-Replay Local Dual-Engine TTS Server
echo   Engines: IndexTTS2 + Qwen3-TTS (Single-Slot 10G VRAM)
echo ================================================

if exist ".venv_tts\Scripts\python.exe" (
    set "PY_EXE=.venv_tts\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

"%PY_EXE%" -m uvicorn tts_server.server:app --host 127.0.0.1 --port 9880
pause
