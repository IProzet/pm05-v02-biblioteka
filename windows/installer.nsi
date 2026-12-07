Unicode true
Name "PM05 Library"
OutFile "PM05-Library-Setup.exe"
InstallDir "$LOCALAPPDATA\PM05-Library"
RequestExecutionLevel user
ShowInstDetails show
Page instfiles
Section
SetOutPath "$INSTDIR"
File "..\*.py"
File "..\requirements.txt"
File "..\README.md"
File /r "..\templates"
File /r "..\static"
File /r "..\examples"
SetOutPath "$INSTDIR\windows"
File "Install.ps1"
ExecWait '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy RemoteSigned -File "$INSTDIR\windows\Install.ps1"' $0
StrCmp $0 0 ok
MessageBox MB_ICONSTOP "Setup failed. Check Python, MySQL and the console log."
SetErrorLevel 1
Abort
ok:
SectionEnd
