[Setup]
AppId=TaskeyTravel
AppName=Taskey
AppVersion={#Version}
AppPublisher=Taskey
AppPublisherURL=https://taskey-travel.vercel.app
DefaultDirName={localappdata}\Programs\Taskey
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=public
OutputBaseFilename=Taskey-{#Version}-Setup
UninstallDisplayIcon={app}\Taskey.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no
[Files]
Source: "..\.cache\CloseTaskey.exe"; Flags: dontcopy
Source: "..\.cache\dist\Taskey\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\.cache\dist\freefall\*"; DestDir: "{app}\freefall"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\Taskey"; Filename: "{app}\Taskey.exe"
Name: "{autodesktop}\Taskey"; Filename: "{app}\Taskey.exe"
[Run]
Filename: "{app}\Taskey.exe"; Description: "Open Taskey"; Flags: nowait postinstall skipifsilent

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Target: String;
begin
  Result := '';
  Target := ExpandConstant('{app}\Taskey.exe');
  if not FileExists(Target) then Exit;
  if not FileExists(ExpandConstant('{tmp}\CloseTaskey.exe')) then
    ExtractTemporaryFile('CloseTaskey.exe');
  if not Exec(ExpandConstant('{tmp}\CloseTaskey.exe'), '"' + Target + '"',
              '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
  begin
    Log(Format('Taskey shutdown failed (%d)', [Code]));
    Result := 'Taskey could not close completely. Close Taskey windows and retry. Your existing installation has not been replaced.';
  end;
end;
