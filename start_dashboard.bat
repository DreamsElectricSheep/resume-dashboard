@echo off
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  echo First run: setting up...
  py -3 -m venv venv || python -m venv venv
  venv\Scripts\python.exe -m pip install -r requirements.txt
)
if not exist .env copy .env.example .env
echo Open http://127.0.0.1:5010 in your browser. Close this window to stop.
venv\Scripts\python.exe app.py
pause
