[Setup]
AppId=SleeveSync
AppName=SleeveSync
AppVersion=1.1.0
DefaultDirName={autopf}\SleeveSync
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=SleeveSync-Setup
SetupIconFile=sleevesync.ico
UninstallDisplayIcon={app}\SleeveSync.exe
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Files]
Source: "..\dist\SleeveSync\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: files; Name: "{app}\motor.exe"

[Icons]
Name: "{autoprograms}\SleeveSync"; Filename: "{app}\SleeveSync.exe"
Name: "{autodesktop}\SleeveSync"; Filename: "{app}\SleeveSync.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SleeveSync.exe"; Description: "{cm:LaunchProgram,SleeveSync}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /TN ""SleeveSync"" /F"; Flags: runhidden; RunOnceId: "autostart"
