@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ================================================
echo   TRPG-Replay 捏新音色工具 (Qwen3-TTS VoiceDesign)
echo   请确保已先启动 1_启动本地TTS服务.bat
echo ================================================
echo.

set /p VOICE_ID="请输入英文音色ID（例如 npc_doctor）: "
set /p VOICE_NAME="请输入中文显示名（例如 神秘医生）: "
set /p VOICE_DESC="请输入音色描述（例如 温和冷静、带点磁性的30岁男声）: "
set /p VOICE_GENDER="请输入性别 [male/female/unknown]（直接回车默认unknown）: "
if "%VOICE_GENDER%"=="" set "VOICE_GENDER=unknown"

if exist ".venv_app\Scripts\python.exe" (
    set "PY_EXE=.venv_app\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

echo.
echo 正在调用本地服务生成音色，请稍候...
"%PY_EXE%" scripts\design_voice.py --id "%VOICE_ID%" --name "%VOICE_NAME%" --desc "%VOICE_DESC%" --gender "%VOICE_GENDER%" --engine qwen3
echo.
pause
