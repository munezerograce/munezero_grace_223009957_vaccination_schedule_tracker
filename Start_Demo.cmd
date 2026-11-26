@echo off
setlocal
cd /d "%~dp0"
set TRACKER_DEMO=1
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto failed
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 goto failed
".venv\Scripts\python.exe" manage.py seed_demo
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8000 in your browser.
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
if errorlevel 1 goto failed
exit /b 0
:failed
echo Demo setup failed. Check the error above.
pause
exit /b 1
