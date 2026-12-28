@echo off
cd /d "%~dp0"
fc /b requirements.txt venv\installed.txt >nul 2>nul && goto run
echo Installing what the dashboard needs. This can take a few minutes...
py -3 -m venv venv 2>nul || python -m venv venv
if errorlevel 1 goto nopython
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
copy /y requirements.txt venv\installed.txt >nul
:run
if "%1"=="install" exit /b 0
start "Resume Dashboard" /min venv\Scripts\python.exe app.py
set "PATH=%PATH%;%USERPROFILE%\.local\bin"
where claude >nul 2>nul
if errorlevel 1 goto noclaude
rem Uses your Claude plan, even if an API key is set on this computer for something else.
set ANTHROPIC_API_KEY=
set ANTHROPIC_AUTH_TOKEN=
rem On one line, because an update can replace this file while Claude Code is open.
call claude "/dashboard" & exit /b
:noclaude
echo Claude Code isn't installed yet. The page in your browser shows how to add it.
pause
exit /b
:nopython
echo Python 3.10 or newer is needed. The download page will open. Install it, then run this again.
start https://www.python.org/downloads/
pause
exit /b 1
:failed
echo Setup didn't finish. Check your internet connection and run this again.
pause
exit /b 1
