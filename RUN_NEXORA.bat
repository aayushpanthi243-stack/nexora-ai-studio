@echo off
title NEXORA AI STUDIO
cd /d %~dp0
echo ============================================
echo   NEXORA AI STUDIO - starting...
echo ============================================
where py >nul 2>nul
if %errorlevel%==0 (set PY=py) else (set PY=python)
%PY% --version >nul 2>nul
if %errorlevel% neq 0 (
  echo Python not found. Install Python 3.11+ from https://www.python.org/downloads/
  echo Tick "Add python.exe to PATH" during install, then run this file again.
  pause
  exit /b 1
)
if not exist .venv (
  echo First run: creating environment and installing packages, wait 1-2 minutes...
  %PY% -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r backend\requirements.txt
)
if not exist .env (
  echo Generating your private server secrets into .env ...
  .venv\Scripts\python -c "import secrets;open('.env','w').write('JWT_SECRET='+secrets.token_urlsafe(48)+'\nENCRYPTION_SECRET='+secrets.token_urlsafe(48)+'\nADMIN_EMAIL=\nPORT=8000\n')"
)
echo Opening http://localhost:8000 in your browser...
start http://localhost:8000
echo Nexora is running. Keep this window open. Press Ctrl+C to stop.
.venv\Scripts\python run.py
pause
