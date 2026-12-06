#define AppName "Minecraft Launcher"
#define AppExe "MinecraftLauncher.exe"
#ifndef AppFiles
  #error AppFiles must point to the PyInstaller distribution
#endif
#ifndef LauncherVersion
  #error LauncherVersion must match launcher_version.py
#endif

[Setup]
AppId={{1BF2D7A7-C8C0-4C5F-ABD1-9E2D27DF3B6C}
AppName={#AppName}
AppVersion={#LauncherVersion}
VersionInfoVersion={#LauncherVersion}
DefaultDirName={localappdata}\Programs\MinecraftLauncher
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputBaseFilename=MinecraftLauncher-Setup
SetupIconFile=..\assets\launcher.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
RestartApplications=no
DisableProgramGroupPage=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#AppFiles}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{app}\_internal\assets\network-host-26.3-fabric.jar"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\assets\launcher.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\assets\launcher.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent runasoriginaluser; Check: IsLauncherUpdate

[Code]
function OpenProcess(Access: Cardinal; Inherit: Boolean; ProcessId: Cardinal): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function UpdateProcessId: Integer;
begin
  Result := StrToIntDef(ExpandConstant('{param:LAUNCHERWAITPID|0}'), 0);
end;

function IsLauncherUpdate: Boolean;
begin
  Result := UpdateProcessId > 0;
end;

function InitializeSetup: Boolean;
var
  LauncherProcess: THandle;
begin
  Result := True;
  if IsLauncherUpdate then begin
    LauncherProcess := OpenProcess($00100000, False, UpdateProcessId);
    if LauncherProcess <> 0 then begin
      Result := WaitForSingleObject(LauncherProcess, 45000) = 0;
      CloseHandle(LauncherProcess);
      if not Result then Log('The old launcher did not exit in time. No update was installed.');
    end;
  end;
end;
