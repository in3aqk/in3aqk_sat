; Installer Windows (Inno Setup): installa per l'utente corrente, senza diritti di amministratore
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
[Setup]
AppId={{6B0E4B52-6C0B-4B57-9B5C-1F5D3A7E2A41}
AppName=IN3AQK Sat
AppVersion={#MyAppVersion}
AppPublisher=IN3AQK
DefaultDirName={autopf}\IN3AQK Sat
DefaultGroupName=IN3AQK Sat
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=in3aqk_sat-{#MyAppVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico
WizardImageFile=wizard.bmp
WizardSmallImageFile=wizard-small.bmp
DisableWelcomePage=no
UninstallDisplayIcon={app}\in3aqk_sat.exe
UninstallDisplayName=IN3AQK Sat
LicenseFile=..\LICENSE
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
[Files]
Source: "..\dist\in3aqk_sat\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"
[Icons]
Name: "{group}\IN3AQK Sat"; Filename: "{app}\in3aqk_sat.exe"
Name: "{autodesktop}\IN3AQK Sat"; Filename: "{app}\in3aqk_sat.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\in3aqk_sat.exe"; Description: "{cm:LaunchProgram,IN3AQK Sat}"; Flags: nowait postinstall skipifsilent
