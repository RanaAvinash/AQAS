; Inno Setup script: turns the PyInstaller folder (dist\AQAS) into one AQAS-Setup.exe.
; Build from the repo root:  iscc /DAppVersion=0.1.0 packaging\windows\aqas.iss
; Installs for the current user only, so no administrator rights are needed.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6B6F1C9E-6A1F-4E0B-9C1E-5A0D2F3C8A41}
AppName=AQAS
AppVersion={#AppVersion}
AppVerName=AQAS {#AppVersion}
AppPublisher=AQAS
DefaultDirName={localappdata}\Programs\AQAS
DefaultGroupName=AQAS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=AQAS-Setup-{#AppVersion}
SetupIconFile=aqas.ico
UninstallDisplayIcon={app}\AQAS.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Remove files from an older version before copying the new ones.
Source: "..\..\dist\AQAS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\AQAS"; Filename: "{app}\AQAS.exe"; Comment: "Qualitative data analysis"
Name: "{group}\Uninstall AQAS"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AQAS"; Filename: "{app}\AQAS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AQAS.exe"; Description: "Start AQAS now"; Flags: nowait postinstall skipifsilent

[Messages]
FinishedLabel=AQAS is installed. Start it from the Start menu; it opens in your browser. Keep the AQAS window open while you work.%n%nYour projects are saved in the AQAS folder in your user folder, and uninstalling AQAS does not delete them.
