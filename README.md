<img src="pc/modules/assets/icon.svg" width="96" alt="">

# SimpleCam

Use a phone as a webcam on Windows 10 and 11.

| Folder   | What it is |
| -------- | ---------- |
| `pc`     | The PC app: connects the phone, shows the preview and controls the webcam |
| `phone`  | The Android app (Expo, TypeScript): sends the camera to the PC |
| `driver` | The virtual camera that other apps see |
| `tests`  | Scripts to try the parts without a phone |

## Build the PC app

Needs Windows 10 or 11, Python 3.11 or newer, and [NSIS 3](https://nsis.sourceforge.io/Download).
Double-click `pc\build.bat`. It creates `pc\dist\SimpleCam-Setup.exe`, which installs the app, the camera
driver and a Windows Firewall rule that lets devices in your own network through.

To start it without building, in PowerShell in this folder:

    python -m pip install -r pc\requirements.txt
    python pc\simplecam.py

Then let Python through Windows Firewall when it asks. Otherwise the phone can't reach the PC.

## Build the phone app

Needs [Node.js](https://nodejs.org) and [Android Studio](https://developer.android.com/studio), started once so it
installs the Android SDK. Double-click `phone\build.bat`. It creates `phone\SimpleCam.apk` and can install it on a
phone that is connected with USB and has USB debugging on. The first build takes a while.

Expo Go can't run this app, because the video goes through native code in `phone\modules\phone-stream`.
The build is signed with the test key of Expo: fine for your own phones, not for the Play Store.
It is built for 64-bit phones, which is nearly every phone since 2017.

Libraries with their own C++ code, like `react-native-safe-area-context`, make file paths that are too long for
Windows and break the build. That is why the app has none.

## Use it

1. Open SimpleCam on the PC.
2. Open SimpleCam on the phone, tap **Scan QR code** and scan the code on the PC.
3. Choose **SimpleCam** as the camera in OBS, Discord, Zoom or a browser.

After that, the phone connects to the same PC by itself when you open the app. If the PC isn't there, it shows the
connect screen. The button next to the code on the PC makes a new code: phones that connected before then have to
scan the QR code again.

The phone only sends video while the app is open on its screen.

To try it without a phone, start the app and run this in a second window:

    python tests\fake_phone.py --turn

Keys in the PC app:

| Key         | Action |
| ----------- | ------ |
| Space       | Start / stop sending to the webcam |
| R / Shift+R | Rotate right / left |
| L           | Lock rotation: the picture stays as it is when you turn the phone |
| M / V       | Mirror / flip |
| C           | Fill the frame: crop to 16:9 instead of black bars |
| S / T       | Switch camera / light |
| F           | Full screen; Esc leaves it |
| Ctrl+,      | Settings, where the keys can be changed |

Settings are saved in `%LOCALAPPDATA%\SimpleCam\settings.json`. A phone needs the 6-digit code from the QR
code to connect. The video goes over your network without encryption, so use it on a network you trust.
What the phone and the PC say to each other is in `pc/PROTOCOL.md`.

To run the tests, close the app, go to the `pc` folder and run `python -m modules.tests.test_simplecam`.

## Try only the camera driver

1. Double-click `driver\install.bat` and accept the administrator prompt.
2. Double-click `driver\bin\x64\check_camera.exe`. It should end with `RESULT: camera works`.
3. Open a terminal in the `tests` folder and send a picture:

       python send_picture.py
       python send_picture.py photo.jpg
       python send_picture.py photo.jpg --rotate 90

   Your own pictures need `python -m pip install pillow`. The color bars need nothing.
4. While it runs, pick **SimpleCam** in OBS, Discord, Zoom or a browser webcam test page.
   Restart the app first if it was open during the install.

Without a sender, the camera shows a still picture with the icon and "No camera connected".
To remove the camera, run `driver\uninstall.bat`.

## Design

    phone ----Wi-Fi----> PC app (Python) --shared memory--> simplecam.dll --> any camera app
                         decode, rotate                     scale, convert

- **DirectShow source filter** in C++, written from scratch. It is a normal DLL, not a kernel
  driver, so it needs no driver signing, no test mode and no reboot.
- **64-bit and 32-bit** DLLs, because each app loads the one that matches it. They need no
  Visual C++ runtime.
- **Shared memory** (`Local\SimpleCam_v1`), three frame slots. Several apps can use the camera
  at once. The layout is in `driver/src/frame_protocol.h`.
- **Formats:** YUY2, NV12 and RGB24 at 1280x720, 1920x1080, 640x480 and 640x360, 30 fps by
  default and up to 60. Input can be any size up to 1920x1080 or 1080x1920. It is scaled to fit
  with black bars.
- **Rotation** belongs in the PC app, so it can change without touching the driver.

## Limits

- The Windows Camera app and some Microsoft Store apps only list Media Foundation cameras, so they
  will not show SimpleCam. A Windows 11 Media Foundation version could be added later and read
  the same shared memory.
- Native ARM64 apps on ARM PCs cannot load it.
- Run the sender as a normal user, not as administrator, and send from one program at a time.
- The DLL is unsigned, so antivirus software may ask about it.

## Install on another PC

Copy `driver\install.bat`, `driver\uninstall.bat` and `driver\bin`, then run `install.bat`.
Nothing needs compiling. To rebuild, use `driver\build.bat` (Visual Studio) or `driver/build.sh`
(Linux or WSL).
