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

[CustomMessages]
russian.DeleteProfiles=Удалить папку сборок Minecraft вместе с мирами, модами и настройками?%n%n%1
english.DeleteProfiles=Delete the Minecraft instances folder and its worlds, mods, and settings?%n%n%1
russian.CloseProcessesFailed=Удаление остановлено. Сохрани мир, выйди из Minecraft и закрой лаунчер. Затем повтори удаление.
english.CloseProcessesFailed=Uninstall stopped. Save your world, exit Minecraft and close the launcher, then uninstall again.
russian.DeleteProfilesFailed=Не удалось полностью удалить папку сборок.%n%n%1
english.DeleteProfilesFailed=Could not completely remove the instances folder.%n%n%1

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#AppFiles}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "uninstall.ps1"; DestDir: "{app}"; Flags: ignoreversion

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

function ProfilesDirectory: String;
begin
  Result := ExpandConstant('{localappdata}\MinecraftLauncher\profiles');
end;

function ProfilesPresent: Boolean;
var
  Item: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(ProfilesDirectory) + '*', Item) then begin
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then begin
          Result := True;
          Exit;
        end;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
  end;
end;

function IsPlainDirectory(const Directory: String): Boolean;
var
  Item: TFindRec;
begin
  Result := False;
  if FindFirst(Directory, Item) then begin
    Result := (Item.Attributes and (FILE_ATTRIBUTE_DIRECTORY or FILE_ATTRIBUTE_REPARSE_POINT)) =
      FILE_ATTRIBUTE_DIRECTORY;
    FindClose(Item);
  end;
end;

procedure PruneEmptyBundleDirectories(const Directory: String);
var
  Item: TFindRec;
begin
  if FindFirst(AddBackslash(Directory) + '*', Item) then begin
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') and
            ((Item.Attributes and (FILE_ATTRIBUTE_DIRECTORY or FILE_ATTRIBUTE_REPARSE_POINT)) =
              FILE_ATTRIBUTE_DIRECTORY) then
          PruneEmptyBundleDirectories(AddBackslash(Directory) + Item.Name);
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
  end;
  RemoveDir(Directory);
end;

procedure RemoveObsoleteBundleFiles;
var
  BundleDirectory, LegacyRuntime: String;
  Item: TFindRec;
begin
  BundleDirectory := ExpandConstant('{app}\_internal');
  if not IsPlainDirectory(ExpandConstant('{app}')) or not IsPlainDirectory(BundleDirectory) then Exit;

  LegacyRuntime := AddBackslash(BundleDirectory) + 'ucrtbase.dll';
  if FindFirst(LegacyRuntime, Item) then begin
    try
      if (Item.Attributes and (FILE_ATTRIBUTE_DIRECTORY or FILE_ATTRIBUTE_REPARSE_POINT)) = 0 then begin
        try
          if GetSHA256OfFile(LegacyRuntime) = '3239227d27667ba20d10a880751924e5719de0078f9fce232d149d383f7681f6' then
            if not DeleteFile(LegacyRuntime) then Log('Could not remove the legacy bundled ucrtbase.dll.');
        except
          Log('Could not check the legacy bundled ucrtbase.dll: ' + GetExceptionMessage);
        end;
      end;
    finally
      FindClose(Item);
    end;
  end;
  PruneEmptyBundleDirectories(BundleDirectory);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Parameters, ErrorMessage: String;
  ResultCode: Integer;
begin
  if CurUninstallStep = usPostUninstall then begin
    RemoveObsoleteBundleFiles;
    Exit;
  end;
  if CurUninstallStep <> usUninstall then Exit;

  Parameters := ExpandConstant('-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{app}\uninstall.ps1"' +
    ' -InstallDirectory "{app}" -LocalAppData "{localappdata}"');
  if not UninstallSilent and ProfilesPresent then
    if SuppressibleMsgBox(FmtMessage(CustomMessage('DeleteProfiles'), [ProfilesDirectory]),
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      Parameters := Parameters + ' -DeleteProfiles';

  if not ExecAndLogOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Parameters,
      ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ResultCode, nil) then begin
    Log(Format('Could not start uninstall cleanup (Windows error %d).', [ResultCode]));
    ErrorMessage := CustomMessage('CloseProcessesFailed');
  end else if ResultCode = 2 then begin
    ErrorMessage := FmtMessage(CustomMessage('DeleteProfilesFailed'), [ProfilesDirectory]);
  end else if ResultCode <> 0 then begin
    ErrorMessage := CustomMessage('CloseProcessesFailed');
  end;

  if ErrorMessage <> '' then begin
    Log(ErrorMessage);
    if not UninstallSilent then SuppressibleMsgBox(ErrorMessage, mbError, MB_OK, IDOK);
    Abort;
  end;
end;
