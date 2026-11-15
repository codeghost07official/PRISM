@echo off
rem Starts J.L. FinCore on this computer using the project's existing Python 3.12 environment.
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Could not find venv\Scripts\python.exe in this folder.
  pause
  exit /b 1
)
venv\Scripts\python.exe -m webapp.app
pause
