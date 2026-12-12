@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/2] 正在后台窗口启动本地 TTS 服务 (http://127.0.0.1:9880)...
start "TRPG-Replay 本地TTS服务" cmd /k "%~dp0\1_启动本地TTS服务.bat"

echo [2/2] 等待服务就绪后启动回声工坊 GUI...
timeout /t 4 /nobreak >nul
call "%~dp0\2_启动回声工坊GUI.bat"
