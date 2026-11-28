; Inno Setup 6 script for the per-user Windows installer.
;
; Build from the repository root after the PyInstaller build and icon generation:
;   ISCC.exe /DMyAppVersion=0.4.0 packaging\windows\mi-fitness-bridge.iss
;
; Requires:
;   dist\mi-fitness-bridge\mi-fitness-bridge.exe
;   packaging\icons\icon.ico
;
; The installer writes only program files under %LOCALAPPDATA%\Programs.
; The uninstaller never deletes the SQLite cache or OS keyring credentials.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#define MyAppName "Mi Fitness Bridge"
#define MyAppPublisher "7Z-F-T"
#define MyAppURL "https://github.com/7Z-F-T/mi_fitness_data_bridge"
#define MyAppExeName "mi-fitness-bridge.exe"

[Setup]
AppId={{AF575E26-043C-43F5-893D-7470FBF1FAA9}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\MiFitnessBridge
DefaultGroupName=Mi Fitness Bridge
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist-installer
OutputBaseFilename=mi-fitness-bridge-{#MyAppVersion}-windows-x64-setup
SetupIconFile=..\icons\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "..\..\dist\mi-fitness-bridge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"; Tasks: desktopicon

[Run]
; Write the initial database path through the app itself so the installer
; respects platformdirs and never overwrites an existing config.json.
Filename: "{app}\{#MyAppExeName}"; Parameters: "database set --path ""{code:GetDatabasePath}"" --if-missing"; Flags: runhidden waituntilterminated; StatusMsg: "Configuring database path..."
Filename: "{app}\{#MyAppExeName}"; Parameters: "desktop"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
var
  DataDirPage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  DataDirPage := CreateInputDirPage(wpSelectDir,
    'Data folder',
    'Where should Mi Fitness Bridge store its SQLite database?',
    'The app will create mi_fitness.db in this folder. If a configuration already exists, it is kept.',
    False, '');
  DataDirPage.Add('');
  DataDirPage.Values[0] := ExpandConstant('{localappdata}\mi-fitness-mcp');
end;

function GetDatabasePath(Param: String): String;
var
  DataDir: String;
begin
  DataDir := DataDirPage.Values[0];
  if DataDir = '' then
    DataDir := ExpandConstant('{localappdata}\mi-fitness-mcp');
  Result := AddBackslash(DataDir) + 'mi_fitness.db';
end;
