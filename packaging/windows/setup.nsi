Unicode True
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!define PRODUCT "窗台来客 BirdView"
!define APPKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\BirdViewJournal"
!define MUI_ICON "${ICONFILE}"
!define MUI_UNICON "${ICONFILE}"
Name "${PRODUCT}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\BirdView"
RequestExecutionLevel user
SetCompressor /SOLID zlib
ShowInstDetails nevershow
ShowUninstDetails nevershow
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\..\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\BirdView.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
Var SkipLinks

Section "BirdView"
  SetShellVarContext current
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/NOINTEGRATION" $1
  ${IfNot} ${Errors}
    StrCpy $SkipLinks "yes"
  ${EndIf}
  IfFileExists "$INSTDIR\.birdview-install" existing
  IfFileExists "$INSTDIR\*.*" invalid safe
  invalid:
    MessageBox MB_ICONSTOP|MB_OK "请使用空目录安装，以免覆盖已有数据。" /SD IDOK
    Abort
  existing:
    ClearErrors
    FileOpen $1 "$INSTDIR\BirdView.exe" a
    IfErrors busy
    FileClose $1
    Goto safe
  busy:
    MessageBox MB_ICONSTOP|MB_OK "请先退出正在运行的窗台来客。" /SD IDOK
    Abort
  safe:
  SetOutPath "$INSTDIR"
  File /r /x opencv_videoio_ffmpeg*.dll "${APPDIR}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  FileOpen $0 "$INSTDIR\.birdview-install" w
  FileWrite $0 "$SkipLinks"
  FileClose $0
  ${If} $SkipLinks != "yes"
    CreateShortcut "$DESKTOP\窗台来客.lnk" "$INSTDIR\BirdView.exe"
    CreateShortcut "$SMPROGRAMS\窗台来客.lnk" "$INSTDIR\BirdView.exe"
    WriteRegStr HKCU "${APPKEY}" "DisplayName" "${PRODUCT}"
    WriteRegStr HKCU "${APPKEY}" "DisplayIcon" "$INSTDIR\BirdView.exe"
    WriteRegStr HKCU "${APPKEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${APPKEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
    WriteRegDWORD HKCU "${APPKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${APPKEY}" "NoRepair" 1
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  IfFileExists "$INSTDIR\.birdview-install" +2
  Abort
  FileOpen $0 "$INSTDIR\.birdview-install" r
  FileRead $0 $SkipLinks
  FileClose $0
  ${If} $SkipLinks != "yes"
    Delete "$DESKTOP\窗台来客.lnk"
    Delete "$SMPROGRAMS\窗台来客.lnk"
    DeleteRegKey HKCU "${APPKEY}"
  ${EndIf}
  !include "${REMOVELIST}"
  Delete "$INSTDIR\.birdview-install"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
