@echo off
setlocal
rem Start the FastAPI dev server (uvicorn --reload) in a dedicated console window.
rem Stop it later with stop.bat, or just close the "fastapi-dev" window.

cd /d "%~dp0"

set HOST=127.0.0.1
set PORT=8000

where uv >nul 2>nul
if errorlevel 1 (
    echo [start] ERROR: "uv" not found in PATH. Install it first: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo [start] ERROR: port %PORT% is already in use. Maybe the server is already running - run stop.bat first.
    pause
    exit /b 1
)

echo [start] Starting dev server: http://%HOST%:%PORT%/docs
echo [start] Logs are printed in the "fastapi-dev" window. Stop the server with stop.bat.
start "fastapi-dev" cmd /k "title fastapi-dev&& uv run uvicorn main:app --reload --host %HOST% --port %PORT%"
pause
exit /b 0
