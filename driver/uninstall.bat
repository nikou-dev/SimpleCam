@echo off
setlocal
title SimpleCam driver uninstall
net session >nul 2>&1
if not errorlevel 1 goto admin
if "%~1"=="--elevated" goto noadmin
echo Asking for administrator rights...
set "PWC_SELF=%~f0"
powershell -NoProfile -Command "Start-Process -FilePath $env:PWC_SELF -ArgumentList '--elevated' -Verb RunAs"
exit /b

:noadmin
echo Administrator rights are needed to remove the camera.
pause
exit /b 1

:admin
set "DEST=%ProgramFiles%\SimpleCam"
if exist "%DEST%\x64\simplecam.dll" "%SystemRoot%\System32\regsvr32.exe" /u /s "%DEST%\x64\simplecam.dll"
if exist "%SystemRoot%\SysWOW64\regsvr32.exe" (
  if exist "%DEST%\x86\simplecam.dll" "%SystemRoot%\SysWOW64\regsvr32.exe" /u /s "%DEST%\x86\simplecam.dll"
) else (
  if exist "%DEST%\x86\simplecam.dll" "%SystemRoot%\System32\regsvr32.exe" /u /s "%DEST%\x86\simplecam.dll"
)
for %%A in (x64 x86) do (
  del /q "%DEST%\%%A\simplecam*" >nul 2>&1
  rmdir "%DEST%\%%A" >nul 2>&1
)
rmdir "%DEST%" >nul 2>&1
echo SimpleCam is removed.
if exist "%DEST%" echo A file is still in use by an open app. Delete "%DEST%" after closing it.
pause
