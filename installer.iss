; VEIL VOICE - per-user Windows GUI installer (Inno Setup 6/7)
#define AppName "VEIL VOICE"
#define AppVersion "0.4.5"
#define AppExe "VeilVoice.exe"

[Setup]
AppId={{A645C21A-3478-4DF9-ACAC-A93AB559E028}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=VEIL VOICE
DefaultDirName={localappdata}\Programs\VEIL VOICE
DefaultGroupName=VEIL VOICE
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist\installer
OutputBaseFilename=VEIL_VOICE_Setup
SetupIconFile=assets\veil.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Ярлыки:"; Flags: unchecked

[Files]
Source: "dist\VeilVoice\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\VEIL VOICE"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\VEIL VOICE"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Запустить VEIL VOICE"; Flags: nowait postinstall skipifsilent
