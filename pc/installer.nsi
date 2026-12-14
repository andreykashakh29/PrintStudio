Unicode true
!include "MUI2.nsh"
Name "PrintStudio 7"
OutFile "PrintStudio_Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\PrintStudio"
InstallDirRegKey HKCU "Software\PrintStudio" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "PrintStudio для Canon PIXMA G3470"
VIProductVersion "8.6.0.0"
VIAddVersionKey "ProductName" "PrintStudio"
VIAddVersionKey "FileDescription" "Установка PrintStudio"
VIAddVersionKey "FileVersion" "8.6"
VIAddVersionKey "LegalCopyright" "PrintStudio"
!define MUI_ICON "launcher\ps.ico"
!define MUI_UNICON "launcher\ps.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Установка PrintStudio 7"
!define MUI_WELCOMEPAGE_TEXT "Программа для Canon PIXMA G3470: печать фото и коллажей, документы и буклеты, редактор PDF, сканер в PDF и копирование, ИИ-помощник.$\r$\n$\r$\nПрава администратора не нужны. Нажмите «Далее»."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\PrintStudio.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Запустить PrintStudio"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"

Section "PrintStudio"
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  File /r "dist\PrintStudio\*"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  CreateShortcut "$DESKTOP\PrintStudio.lnk" "$INSTDIR\PrintStudio.exe" "" "$INSTDIR\ps.ico"
  CreateDirectory "$SMPROGRAMS\PrintStudio"
  CreateShortcut "$SMPROGRAMS\PrintStudio\PrintStudio.lnk" "$INSTDIR\PrintStudio.exe" "" "$INSTDIR\ps.ico"
  CreateShortcut "$SMPROGRAMS\PrintStudio\Удалить PrintStudio.lnk" "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "Software\PrintStudio" "InstallDir" "$INSTDIR"
  !define UK "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrintStudio"
  WriteRegStr HKCU "${UK}" "DisplayName" "PrintStudio 7"
  WriteRegStr HKCU "${UK}" "DisplayVersion" "8.6"
  WriteRegStr HKCU "${UK}" "Publisher" "PrintStudio"
  WriteRegStr HKCU "${UK}" "DisplayIcon" "$INSTDIR\ps.ico"
  WriteRegStr HKCU "${UK}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UK}" "NoModify" 1
  WriteRegDWORD HKCU "${UK}" "NoRepair" 1
  ; «Открыть с помощью» → PrintStudio
  WriteRegStr HKCU "Software\Classes\Applications\PrintStudio.exe\shell\open\command" "" '"$INSTDIR\PrintStudio.exe" "%1"'
  WriteRegStr HKCU "Software\Classes\Applications\PrintStudio.exe\SupportedTypes" ".pdf" ""
  WriteRegStr HKCU "Software\Classes\Applications\PrintStudio.exe\SupportedTypes" ".jpg" ""
  WriteRegStr HKCU "Software\Classes\Applications\PrintStudio.exe\SupportedTypes" ".png" ""
SectionEnd

Section "Uninstall"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\PrintStudio.exe"
  Delete "$INSTDIR\ps.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\PrintStudio.lnk"
  Delete "$SMPROGRAMS\PrintStudio\PrintStudio.lnk"
  Delete "$SMPROGRAMS\PrintStudio\Удалить PrintStudio.lnk"
  RMDir "$SMPROGRAMS\PrintStudio"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\PrintStudio"
  DeleteRegKey HKCU "Software\Classes\Applications\PrintStudio.exe"
  DeleteRegKey HKCU "Software\PrintStudio"
SectionEnd
