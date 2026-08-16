@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo      TEZCODEMARS CRM - Windows Launcher
echo ==========================================
where py >nul 2>nul
if %errorlevel%==0 (
  set PY=py
) else (
  set PY=python
)
%PY% -m pip install -r backend\requirements.txt
if %errorlevel% neq 0 (
  echo.
  echo Failed to install dependencies.
  pause
  exit /b 1
)
echo.
echo Starting TEZCODEMARS CRM...
echo Open: http://127.0.0.1:8000
echo Admin: Admin / Admin00000000
echo Master: Botir / Botir00000000
echo.
%PY% -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
