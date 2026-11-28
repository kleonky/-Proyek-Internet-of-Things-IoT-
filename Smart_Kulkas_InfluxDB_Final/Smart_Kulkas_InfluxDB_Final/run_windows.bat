@echo off
cd /d "%~dp0"
if not exist .venv (
  py -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env (
  copy .env.example .env
  echo.
  echo File .env dibuat. Isi kredensial CloudAMQP dan InfluxDB Cloud terlebih dahulu.
  notepad .env
  pause
  exit /b 1
)
python backend.py
pause
