@echo off
cd /d "%~dp0"
set UTILITYHUB_LOCAL_PRINT=1
set PORT=3001
python -m pip install -r requirements.txt
if errorlevel 1 goto failed
python main.py
:failed
pause
