; Inno Setup script for the Windows installer (UNTESTED). Built by packaging/windows/build.py when Inno Setup is installed.
; Installs per user (no administrator rights needed), adds a start menu entry and an optional desktop icon.
#ifndef Suffix
  #define Suffix ""
#endif
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppName=jansbookscanner
AppVersion={#AppVersion}
AppPublisher=Jan Feuerbacher
AppPublisherURL=https://github.com/Punshnut/jansbookscanner
DefaultDirName={localappdata}\jansbookscanner
DefaultGroupName=jansbookscanner
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=jansbookscanner-{#AppVersion}-windows-setup{#Suffix}
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
UninstallDisplayName=jansbookscanner
[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\jansbookscanner"; Filename: "{app}\jansbookscanner.exe"
Name: "{autodesktop}\jansbookscanner"; Filename: "{app}\jansbookscanner.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; Flags: unchecked
[Run]
Filename: "{app}\jansbookscanner.exe"; Description: "Start jansbookscanner"; Flags: nowait postinstall skipifsilent
