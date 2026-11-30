; Inno Setup 6.3 or newer. Built by build_windows.bat (or: iscc /DMyAppVersion=0.1.0 installer\PBRAtlasGenerator.iss)
#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
#endif
#define MyAppName "PBR Texture Atlas Generator"
#define MyAppExe "PBRAtlasGenerator.exe"

[Setup]
; Fixed GUID: it identifies the application so that new versions upgrade the old one. Never change it.
AppId={{8D2B6C3E-5F0A-4B7B-9E21-6A1D4C7F3B90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
DefaultDirName={autopf}\PBRAtlasGenerator
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Per-user install by default (no administrator needed); the user may choose "for all users" in the dialog.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=PBRAtlasGenerator-Setup-{#MyAppVersion}
SetupIconFile=..\pbr_atlas\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Tells Explorer to refresh file associations after (un)installing.
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "assoc"; Description: "Open .pbratlas project files with {#MyAppName} (double-click)"; GroupDescription: "File associations:"

[Files]
Source: "..\dist\PBRAtlasGenerator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; HKA = HKLM for an all-users install, HKCU for a per-user install.
Root: HKA; Subkey: "Software\Classes\.pbratlas"; ValueType: string; ValueName: ""; ValueData: "PBRAtlasGenerator.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PBRAtlasGenerator.Project"; ValueType: string; ValueName: ""; ValueData: "PBR Atlas project"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PBRAtlasGenerator.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExe},0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\PBRAtlasGenerator.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExe}"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
