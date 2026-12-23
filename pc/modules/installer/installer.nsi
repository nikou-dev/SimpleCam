; Built by build.py. Needs admin rights, because Windows only takes a camera for all users.
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimpleCam"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"

Name "SimpleCam"
OutFile "${OUTPUT}"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "SimpleCam"
VIAddVersionKey "FileDescription" "SimpleCam Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" ""

!define MUI_WELCOMEPAGE_TITLE "Install SimpleCam"
!define MUI_WELCOMEPAGE_TEXT "This installs the app and the camera that other apps can choose. It also lets phones in your own network through Windows Firewall to SimpleCam.$\r$\n$\r$\nClick Install to continue."
!define MUI_FINISHPAGE_TITLE "SimpleCam is installed"
!define MUI_FINISHPAGE_TEXT "Restart apps that were open, so they find the new camera."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start SimpleCam"
!define MUI_FINISHPAGE_RUN_FUNCTION StartApp
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Explorer starts it as the normal user. As admin, other apps couldn't get its pictures.
Function StartApp
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\app\SimpleCam.exe"'
FunctionEnd

; A fixed folder: driver\install.bat puts the camera in the same place.
!macro INIT un
Function ${un}.onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "SimpleCam needs 64-bit Windows." /SD IDOK
    Abort
  ${EndIf}
  StrCpy $INSTDIR "$PROGRAMFILES64\SimpleCam"
FunctionEnd
!macroend
!insertmacro INIT ""
!insertmacro INIT "un"

!macro WAIT_UNTIL_CLOSED un
Function ${un}WaitUntilClosed
  retry:
  IfFileExists "$INSTDIR\app\SimpleCam.exe" 0 done
  ClearErrors
  FileOpen $0 "$INSTDIR\app\SimpleCam.exe" a ; fails while it is running
  IfErrors 0 closed
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "SimpleCam is open. Close it and click Retry." /SD IDCANCEL IDRETRY retry
  SetErrorLevel 1
  Quit
  closed:
  FileClose $0
  done:
FunctionEnd
!macroend
!insertmacro WAIT_UNTIL_CLOSED ""
!insertmacro WAIT_UNTIL_CLOSED "un."

; This installer is a 32-bit program: Sysnative is the 64-bit system folder, SYSDIR the 32-bit one.
!macro CAMERA arch regsvr
  SetOutPath "$INSTDIR\${arch}"
  Delete "$INSTDIR\${arch}\*.old"
  ClearErrors
  Delete "$INSTDIR\${arch}\simplecam.dll"
  ${If} ${Errors} ; an app is using it, but Windows still allows renaming
    System::Call 'kernel32::GetTickCount() i .r1'
    Rename "$INSTDIR\${arch}\simplecam.dll" "$INSTDIR\${arch}\simplecam.$1.old"
    Delete /REBOOTOK "$INSTDIR\${arch}\simplecam.$1.old"
  ${EndIf}
  File "${DRIVER}\${arch}\simplecam.dll"
  ExecWait '"${regsvr}" /s "$INSTDIR\${arch}\simplecam.dll"' $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION "The ${arch} camera could not be registered (error $0)." /SD IDOK
  ${EndIf}
!macroend

; Before 1.1 this was called PhoneWebcam.
!macro REMOVE_OLD_CAMERA arch regsvr
  ${If} ${FileExists} "$1\${arch}\phonewebcam.dll"
    ExecWait '"${regsvr}" /u /s "$1\${arch}\phonewebcam.dll"'
  ${EndIf}
!macroend
Function RemoveOldName
  StrCpy $1 "$PROGRAMFILES64\PhoneWebcam"
  IfFileExists "$1\*.*" 0 done
  ${If} ${FileExists} "$LOCALAPPDATA\PhoneWebcam\settings.json"
  ${AndIfNot} ${FileExists} "$LOCALAPPDATA\SimpleCam\settings.json"
    CreateDirectory "$LOCALAPPDATA\SimpleCam"
    CopyFiles /SILENT "$LOCALAPPDATA\PhoneWebcam\settings.json" "$LOCALAPPDATA\SimpleCam\settings.json"
  ${EndIf}
  ${If} ${FileExists} "$1\Uninstall.exe"
    again:
    ExecWait '"$1\Uninstall.exe" /S _?=$1' $0
    ${If} $0 != 0
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "PhoneWebcam, the old version, is open. Close it and click Retry." /SD IDCANCEL IDRETRY again
      SetErrorLevel 1
      Quit
    ${EndIf}
  ${EndIf}
  !insertmacro REMOVE_OLD_CAMERA "x64" "$WINDIR\Sysnative\regsvr32.exe"
  !insertmacro REMOVE_OLD_CAMERA "x86" "$SYSDIR\regsvr32.exe"
  RMDir /r /REBOOTOK "$1"
  done:
FunctionEnd

Section
  Call WaitUntilClosed
  DetailPrint "Looking for the old version..."
  Call RemoveOldName
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR\app"
  File /r "${APP}\*"
  DetailPrint "Installing the camera..."
  !insertmacro CAMERA "x64" "$WINDIR\Sysnative\regsvr32.exe"
  !insertmacro CAMERA "x86" "$SYSDIR\regsvr32.exe"
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  DetailPrint "Letting phones in your network through the firewall..."
  nsExec::Exec 'netsh advfirewall firewall delete rule name="SimpleCam"'
  Pop $0
  nsExec::Exec 'netsh advfirewall firewall add rule name="SimpleCam" dir=in action=allow protocol=TCP remoteip=localsubnet program="$INSTDIR\app\SimpleCam.exe"'
  Pop $0

  SetShellVarContext all
  CreateShortCut "$SMPROGRAMS\SimpleCam.lnk" "$INSTDIR\app\SimpleCam.exe"
  SetRegView 64
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayName" "SimpleCam"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\app\SimpleCam.exe"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "EstimatedSize" $0
SectionEnd

Section "Uninstall"
  Call un.WaitUntilClosed
  ExecWait '"$WINDIR\Sysnative\regsvr32.exe" /u /s "$INSTDIR\x64\simplecam.dll"'
  ExecWait '"$SYSDIR\regsvr32.exe" /u /s "$INSTDIR\x86\simplecam.dll"'
  nsExec::Exec 'netsh advfirewall firewall delete rule name="SimpleCam"'
  Pop $0
  SetShellVarContext all
  Delete "$SMPROGRAMS\SimpleCam.lnk"
  SetShellVarContext current
  RMDir /r "$LOCALAPPDATA\SimpleCam" ; the saved settings
  SetOutPath "$TEMP"
  RMDir /r /REBOOTOK "$INSTDIR"
  SetRegView 64
  DeleteRegKey HKLM "${UNINSTALL_KEY}"
SectionEnd
