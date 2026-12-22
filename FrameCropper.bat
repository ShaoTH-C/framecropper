@echo off
setlocal
cd /d "%~dp0"
set "PY="
if exist ".venv\Scripts\pythonw.exe" set "PY=%~dp0.venv\Scripts\pythonw.exe"
if not defined PY if exist "%USERPROFILE%\.conda\environments.txt" (
  for /f "usebackq delims=" %%e in ("%USERPROFILE%\.conda\environments.txt") do (
    if /i "%%~nxe"=="framecrop" if exist "%%e\pythonw.exe" set "PY=%%e\pythonw.exe"
  )
)
if not defined PY set "PY=pythonw"
start "" "%PY%" "%~dp0run.py" %*
