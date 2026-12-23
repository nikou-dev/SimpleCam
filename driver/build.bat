@echo off
rem Optional: rebuild with Visual Studio (needs "Desktop development with C++").
setlocal
cd /d "%~dp0"
set "VSW=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
set VS=
if exist "%VSW%" for /f "usebackq delims=" %%I in (`"%VSW%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%I"
if not defined VS echo Visual Studio C++ tools not found.& pause & exit /b 1
call :one x64 amd64 || goto bad
call :one x86 amd64_x86 || goto bad
echo Build OK & pause & exit /b 0
:bad
echo Build FAILED & pause & exit /b 1

:one
setlocal
call "%VS%\VC\Auxiliary\Build\vcvarsall.bat" %2 >nul
if not exist bin\%1 mkdir bin\%1
if not exist obj\%1 mkdir obj\%1
set F=/nologo /O2 /MT /EHsc /DUNICODE /D_WIN32_WINNT=0x0A00 /D_CRT_SECURE_NO_WARNINGS /Foobj\%1\
set L=strmiids.lib ole32.lib oleaut32.lib uuid.lib user32.lib advapi32.lib
cl %F% /LD src\simplecam.cpp /Fe:bin\%1\simplecam.dll /link /DEF:src\simplecam.def /IMPLIB:obj\%1\simplecam.lib %L% || exit /b 1
cl %F% src\check_camera.cpp /Fe:bin\%1\check_camera.exe /link %L% || exit /b 1
exit /b 0
