; CXscale's Windows installer. build_installer.py compiles it, passing VERSION, VERSION4 (a.b.c.d), STAGE (the
; folder to install: python\ with CXscale in it, the icon and the license) and OUTFILE.
;
; For the one user, with no administrator rights: into %LOCALAPPDATA%\Programs\CXscale, with a Start menu and a
; desktop shortcut and an entry in Windows' list of apps. Sets and builds are in %USERPROFILE%\.cxscale, not here,
; so a new version or an uninstall leaves them be.

Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

!ifndef VERSION
  !error "VERSION isn't set: build it with packaging\windows\build_installer.py"
!endif

!define APP "CXscale"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP}"
!define UNINSTALLER "Uninstall CXscale.exe"

Name "${APP} ${VERSION}"
OutFile "${OUTFILE}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "Software\${APP}" "InstallDir"
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "${APP} ${VERSION}"

VIProductVersion "${VERSION4}"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "${APP} ${VERSION} setup"
VIAddVersionKey "CompanyName" "CXscale contributors"
VIAddVersionKey "LegalCopyright" "AGPL-3.0-or-later"

!define MUI_ICON "${STAGE}\cxscale.ico"
!define MUI_UNICON "${STAGE}\cxscale.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "This puts CXscale on this computer, with everything it needs to run. You don't need Python.$\r$\n$\r$\nThe first time it opens, CXscale offers to download the two things it builds parts from: the LDraw parts library (about 100 MB) and Blender (free, into CXscale's own folder).$\r$\n$\r$\nNo administrator rights are needed."
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "-m cxscale"
!define MUI_FINISHPAGE_RUN_TEXT "Open CXscale"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${STAGE}\LICENSE.txt"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "CXscale"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  ; an older version that is open holds its files: close it first (cxscale stop), or they can't be replaced
  IfFileExists "$INSTDIR\python\pythonw.exe" 0 +2
    ExecWait '"$INSTDIR\python\pythonw.exe" -m cxscale stop'
  ; an older version's packages go first, so none is left behind to mix with the new ones
  RMDir /r "$INSTDIR\python"
  File /r "${STAGE}\*.*"
  WriteUninstaller "$INSTDIR\${UNINSTALLER}"

  ; the shortcuts start in the install folder: SetOutPath above sets it
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\python\pythonw.exe" "-m cxscale" "$INSTDIR\cxscale.ico" 0 SW_SHOWNORMAL "" "Print any brick set at 1x to 10x"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\python\pythonw.exe" "-m cxscale" "$INSTDIR\cxscale.ico" 0 SW_SHOWNORMAL "" "Print any brick set at 1x to 10x"

  WriteRegStr HKCU "Software\${APP}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "CXscale contributors"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\cxscale.ico"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\${UNINSTALLER}"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\${UNINSTALLER}" /S'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ; CXscale open: close it first, or its files can't be removed
  IfFileExists "$INSTDIR\python\pythonw.exe" 0 +2
    ExecWait '"$INSTDIR\python\pythonw.exe" -m cxscale stop'
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  ; only what the installer put here (never the whole folder: someone may have chosen one with their own files in it)
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\cxscale.ico"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\${UNINSTALLER}"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\${APP}"
SectionEnd
