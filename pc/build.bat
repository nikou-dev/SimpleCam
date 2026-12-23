@echo off
rem Builds dist\SimpleCam-Setup.exe. Needs Python 3.11 or newer, and NSIS for the installer.
setlocal
cd /d "%~dp0"
if not exist "dist\venv\Scripts\python.exe" python -m venv dist\venv
if errorlevel 1 goto failed
dist\venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt -r modules\installer\requirements.txt
if errorlevel 1 goto failed
dist\venv\Scripts\python modules\installer\build.py
if errorlevel 1 goto failed
explorer dist
pause
exit /b 0
:failed
echo.
echo The build did not finish. The reason is above.
pause
exit /b 1
