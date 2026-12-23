@echo off
chcp 65001 >nul
cd /d "%~dp0"
REM (see docs/INSTALL_RUN.md)
REM (see docs/INSTALL_RUN.md)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
set "MCMS_EXIT=%ERRORLEVEL%"
if not "%MCMS_EXIT%"=="0" (
  echo.
  echo Setup or run failed. Copy the error above and send it to me.
  pause
)
exit /b %MCMS_EXIT%
