@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    python -m venv .venv || goto :fail
    .venv\Scripts\python -m pip install --require-hashes -r requirements.txt || goto :fail
)
cd backend
set PYTHONPATH=%CD%
set HOST=
set PORT=
for /f "tokens=1,2" %%a in ('..\.venv\Scripts\python -c "from app.config import Settings; s = Settings(); print(s.host, s.port)"') do (
    set HOST=%%a
    set PORT=%%b
)
if not defined PORT (
    echo Could not read host and port from the configuration.
    goto :fail
)
netstat -ano -p tcp | findstr /r /c:":%PORT% .*LISTENING" >nul && (
    echo Port %PORT% is already in use. Close the other instance and try again.
    goto :fail
)
..\.venv\Scripts\python -m app.cli.secure_files || goto :fail
..\.venv\Scripts\python -m alembic -c ..\alembic.ini upgrade head || goto :fail
start "" powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0scripts\tray.ps1" -Root "%~dp0." -HostName %HOST% -Port %PORT%
endlocal
exit /b 0

:fail
echo.
echo Expense Tracker failed to start.
pause
endlocal
exit /b 1
