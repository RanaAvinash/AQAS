@echo off
rem Install AQAS on Windows. Double-click, or run: scripts\install.bat [--with-transcription]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set AQAS_EXIT=%ERRORLEVEL%
pause
exit /b %AQAS_EXIT%
