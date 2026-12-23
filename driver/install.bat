@echo off
setlocal
title SimpleCam driver install
net session >nul 2>&1
if not errorlevel 1 goto admin
if "%~1"=="--elevated" goto noadmin
echo Asking for administrator rights...
set "PWC_SELF=%~f0"
powershell -NoProfile -Command "Start-Process -FilePath $env:PWC_SELF -ArgumentList '--elevated' -Verb RunAs"
exit /b

:noadmin
echo Administrator rights are needed to register the camera.
pause
exit /b 1

:admin
set "SRC=%~dp0bin"
set "DEST=%ProgramFiles%\SimpleCam"
set FAILED=
if not exist "%SRC%\x86\simplecam.dll" goto missing
if not exist "%SRC%\x64\simplecam.dll" goto missing

rem Before 1.1 this was called PhoneWebcam.
set "OLD=%ProgramFiles%\PhoneWebcam"
if exist "%OLD%\x64\phonewebcam.dll" "%SystemRoot%\System32\regsvr32.exe" /u /s "%OLD%\x64\phonewebcam.dll"
if exist "%OLD%\x86\phonewebcam.dll" if exist "%SystemRoot%\SysWOW64\regsvr32.exe" "%SystemRoot%\SysWOW64\regsvr32.exe" /u /s "%OLD%\x86\phonewebcam.dll"
for %%A in (x64 x86) do (
  del /q "%OLD%\%%A\phonewebcam*" >nul 2>&1
  rmdir "%OLD%\%%A" >nul 2>&1
)
rmdir "%OLD%" >nul 2>&1

if exist "%SystemRoot%\SysWOW64\regsvr32.exe" (
  call :put x64 "%SystemRoot%\System32\regsvr32.exe"
  call :put x86 "%SystemRoot%\SysWOW64\regsvr32.exe"
) else (
  call :put x86 "%SystemRoot%\System32\regsvr32.exe"
)
echo.
if defined FAILED (
  echo INSTALL FAILED. Close all apps that use a camera and try again.
) else (
  echo SimpleCam is installed. Restart browsers and video apps so they see it.
)
echo.
pause
if defined FAILED exit /b 1
exit /b 0

:missing
echo The driver files are missing from "%SRC%".
echo Keep install.bat next to the bin folder.
pause
exit /b 1

:put
if not exist "%DEST%\%1" mkdir "%DEST%\%1"
del /q "%DEST%\%1\*.old" >nul 2>&1
copy /y "%SRC%\%1\simplecam.dll" "%DEST%\%1\" >nul 2>&1
if not errorlevel 1 goto register
rem The old DLL is in use. Windows still allows renaming it.
ren "%DEST%\%1\simplecam.dll" "simplecam.%RANDOM%.old" >nul 2>&1
copy /y "%SRC%\%1\simplecam.dll" "%DEST%\%1\" >nul 2>&1
if errorlevel 1 goto putfail
:register
%2 /s "%DEST%\%1\simplecam.dll"
if errorlevel 1 goto putfail
echo   %1 driver: OK
exit /b 0
:putfail
echo   %1 driver: FAILED
set FAILED=1
exit /b 1
