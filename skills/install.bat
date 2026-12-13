@echo off
echo ============================================
echo  Installing RplGenStudio skills for ZCode
echo ============================================
echo.
echo Target: %USERPROFILE%\.agents\skills\
echo.

xcopy /E /I /Y "%~dp0rplgen-studio" "%USERPROFILE%\.agents\skills\rplgen-studio" >nul
if errorlevel 1 goto :fail

xcopy /E /I /Y "%~dp0rplgen-polish" "%USERPROFILE%\.agents\skills\rplgen-polish" >nul
if errorlevel 1 goto :fail

echo [OK] rplgen-studio  installed
echo [OK] rplgen-polish  installed
echo.
echo Done! Restart your ZCode session to load the skills.
echo (Enter "/" in ZCode to verify they appear.)
echo.
pause
exit /b 0

:fail
echo [ERROR] Install failed. Try copying the two folders manually to:
echo   %USERPROFILE%\.agents\skills\
echo.
pause
exit /b 1
