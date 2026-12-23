@echo off
rem Builds SimpleCam.apk. Needs Node.js, a JDK and the Android SDK (both come with Android Studio).
setlocal
cd /d "%~dp0"
if not defined ANDROID_HOME set "ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk"
if not exist "%ANDROID_HOME%" (
  echo The Android SDK is not in "%ANDROID_HOME%". Install Android Studio, or set ANDROID_HOME.
  goto failed
)
if not defined JAVA_HOME if exist "%ProgramFiles%\Android\Android Studio\jbr" set "JAVA_HOME=%ProgramFiles%\Android\Android Studio\jbr"
set CI=1
call npm install --no-audit --no-fund
if errorlevel 1 goto failed
call npx expo prebuild --platform android --clean --no-install
if errorlevel 1 goto failed
cd android
call gradlew.bat assembleRelease
if errorlevel 1 goto failed
cd ..
copy /y android\app\build\outputs\apk\release\app-release.apk SimpleCam.apk >nul
if errorlevel 1 goto failed
echo.
echo Built "%~dp0SimpleCam.apk"
set "ADB=%ANDROID_HOME%\platform-tools\adb.exe"
if not exist "%ADB%" goto done
echo.
choice /m "Install it on the phone that is connected with USB"
if errorlevel 2 goto done
"%ADB%" install -r SimpleCam.apk
:done
pause
exit /b 0
:failed
echo.
echo The build did not finish. The reason is above.
pause
exit /b 1
