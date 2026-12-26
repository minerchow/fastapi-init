@echo off
setlocal
rem Stop the FastAPI dev server started by start.bat.
rem Keep PORT in sync with start.bat.

set PORT=8000

rem Kill the "fastapi-dev" console window first (covers the uvicorn --reload supervisor).
taskkill /f /t /fi "WINDOWTITLE eq fastapi-dev*" >nul 2>&1

set FOUND=
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r /c:":%PORT% .*LISTENING"') do (
    set FOUND=%%a
    echo [stop] Stopping process PID %%a on port %PORT% ...
    taskkill /f /t /pid %%a >nul 2>&1
)

ping -n 2 127.0.0.1 >nul

rem Close a leftover "fastapi-dev" window if the port-kill path above left it open.
taskkill /f /t /fi "WINDOWTITLE eq fastapi-dev*" >nul 2>&1

netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul 2>nul
if errorlevel 1 (
    echo [stop] OK: nothing listening on port %PORT%. Dev server stopped.
) else (
    echo [stop] WARNING: port %PORT% is still in use. Check with: netstat -ano ^| findstr :%PORT%
)
pause
