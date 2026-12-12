@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PATH=%~dp0bin;%~dp0replay_app;%PATH%
echo ============================================================
echo   TRPG-Replay Studio (Web AI IDE)
echo   URL: http://127.0.0.1:9890
echo   提示：如需配音/捏音色，请同时运行 1_启动本地TTS服务.bat
echo ============================================================
start "" http://127.0.0.1:9890
"%~dp0.venv_app\Scripts\python.exe" -m uvicorn studio_server.app:app --host 127.0.0.1 --port 9890
pause
