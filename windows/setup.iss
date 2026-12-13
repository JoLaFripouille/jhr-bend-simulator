[Setup]
AppId={{472A42BC-4409-4E3A-BDE3-8BD36DA61660}
AppName=JHR Bend Simulator
AppPublisher=JHR
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
DefaultDirName={autopf}\JHR Bend Simulator
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=jhr-bend.ico
UninstallDisplayIcon={app}\JHRBend.exe
OutputBaseFilename=JHR-Bend-Setup-{#AppVersion}-x64
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
Uninstallable=not IsTest
UsePreviousAppDir=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\JHR Bend Simulator"; Filename: "{app}\JHRBend.exe"; IconFilename: "{app}\_internal\jhr-bend.ico"; AppUserModelID: "JHR.BendSimulator"; Check: not IsTest
Name: "{autodesktop}\JHR Bend Simulator"; Filename: "{app}\JHRBend.exe"; IconFilename: "{app}\_internal\jhr-bend.ico"; AppUserModelID: "JHR.BendSimulator"; Tasks: desktopicon; Check: not IsTest

[Run]
Filename: "{app}\JHRBend.exe"; Description: "{cm:LaunchProgram,JHR Bend Simulator}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\JHRBend.exe"; Flags: nowait; Check: RestartAfterUpgrade

[Code]
function IsTest: Boolean;
begin
  Result := ExpandConstant('{param:JHRTEST|0}') = '1';
end;

function RestartAfterUpgrade: Boolean;
begin
  Result := WizardSilent and not IsTest and (ExpandConstant('{param:JHRUPDATE|0}') = '1');
end;
