@echo off
cd /d "%~dp0"
if exist venv\installed.txt goto run
echo First run: setting up...
py -3 -m venv venv 2>nul || python -m venv venv
if errorlevel 1 goto nopython
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo ok> venv\installed.txt
:run
if not exist .env copy .env.example .env >nul
venv\Scripts\python.exe app.py
pause
exit /b
:nopython
echo Python 3.10 or newer is needed. Get it from https://www.python.org/downloads/ and run this again.
pause
exit /b 1
:failed
echo Setup didn't finish. Check your internet connection and run this again.
pause
exit /b 1
