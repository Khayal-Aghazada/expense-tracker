@echo off
start "" /b powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0scripts\tray.ps1" -Root "%~dp0." -HostName 127.0.0.1 -Port 8086 -IconPath "%~dp0scripts\app.ico"
exit /b 0
