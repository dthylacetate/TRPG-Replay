@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%CD%\bin;%PATH%"

echo ================================================
echo   TRPG-Replay 本地双引擎 TTS 服务
echo   引擎: IndexTTS2 + Qwen3-TTS (3080 10G 单槽显存)
echo   地址: http://127.0.0.1:9880
echo ================================================

if exist ".venv_tts\Scripts\python.exe" (
    set "PY_EXE=.venv_tts\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

"%PY_EXE%" -m uvicorn tts_server.server:app --host 127.0.0.1 --port 9880
pause
