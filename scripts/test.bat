@echo off
setlocal
cd /d "%~dp0.."
set RESULT=0
cd backend
set PYTHONPATH=%CD%
..\.venv\Scripts\python -m pytest tests
if errorlevel 1 set RESULT=1
cd ..
.venv\Scripts\python -m pip_audit -r requirements-dev.txt --require-hashes
if errorlevel 1 set RESULT=1
echo.
if %RESULT%==0 (echo All checks passed.) else (echo Checks FAILED.)
pause
endlocal & exit /b %RESULT%
