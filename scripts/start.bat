@echo off
rem Start AQAS on Windows. Double-click this file; keep the window open while you work.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 pause
