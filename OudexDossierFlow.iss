; Oudex Flow installer (Inno Setup 6). Built by build_installer.ps1, which gives AppVersion.
;
; - The program goes to Program Files; the data stay in %APPDATA%\OudexDossierFlow of each user.
; - No data are shipped.

#ifndef AppVersion
  #error Start build_installer.ps1: it gives the version
#endif
#define AppName "Oudex Flow"
#define AppPublisher "Oudex"
#define AppExeName "Oudex Flow.exe"

; Folder made by PyInstaller
#define BuildOutputDir "dist\Oudex Flow"

; build_installer.ps1 defines Internal when it ships manifest.private.json: addresses of an organisation.

[Setup]
; Never change AppId, nor the 32-bit install mode: Windows would keep the old version beside the new one.
AppId={{7B6D81C7-0D1A-4B30-9C6D-77D7F7B4B0A1}}
AppName={#AppName}
AppVersion={#AppVersion}
; Without the version, which is in AppVersion and in the name of the installer.
AppVerName={#AppName}
AppPublisher={#AppPublisher}
UninstallDisplayName={#AppName}

DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
WizardStyle=modern

PrivilegesRequired=admin
; What Python needs. Qt asks for Windows 10 1809, but no computer that runs an older Oudex is turned away.
ArchitecturesAllowed=x64compatible
MinVersion=10.0

SetupIconFile=OudexDossierFlow.ico
UninstallDisplayIcon={app}\{#AppExeName}

OutputDir=installer_out
OutputBaseFilename=Oudex_Flow_Setup_{#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup {#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}

Compression=lzma2
SolidCompression=yes

CloseApplications=force
RestartApplications=no

; Asked only when Windows has none of the languages below.
ShowLanguageDialog=auto

[Languages]
; The first one is used when Windows has another language.
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
fr.StillOpen=Oudex Flow est encore ouvert. Fermez-le, puis cliquez sur Réessayer.
en.StillOpen=Oudex Flow is still open. Close it, then click Retry.
ar.StillOpen=ما زال Oudex Flow مفتوحًا. أغلقه ثم انقر «إعادة المحاولة».
fr.InternalVersion=Cet ordinateur a une version interne d'Oudex Flow, préparée pour une organisation. Cet installateur public ne contient pas l'adresse de vos mises à jour.%n%nUtilisez plutôt l'installateur interne, ou la mise à jour proposée dans Oudex Flow. Vos données ne sont touchées dans aucun cas.%n%nInstaller quand même la version publique ?
en.InternalVersion=This computer has an internal version of Oudex Flow, made for an organisation. This public installer does not have the address of your updates.%n%nUse the internal installer instead, or the update offered in Oudex Flow. Your data are not touched in either case.%n%nInstall the public version anyway?
ar.InternalVersion=على هذا الحاسوب نسخة داخلية من Oudex Flow أُعدّت لمؤسسة. هذا المثبّت العام لا يحتوي على عنوان تحديثاتكم.%n%nاستعمل المثبّت الداخلي أو التحديث الذي يعرضه Oudex Flow. لن تُمَسّ بياناتك في الحالتين.%n%nهل تريد تثبيت النسخة العامة رغم ذلك؟

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BuildOutputDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
{ The previous version is set aside while the new one is copied. A cancelled or failed installation gives it
  back whole, and none of its libraries stays beside those of the new version. }
var
  SetAside: Boolean;

function InApp(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

procedure MoveFile(Name, Source, Target: String);
begin
  if FileExists(Source + Name) and not FileExists(Target + Name) then
    RenameFile(Source + Name, Target + Name);
end;

procedure SetPreviousVersionAside;
var
  Attempts: Integer;
begin
  DelTree(InApp('_internal.old'), True, True, True);
  if DirExists(InApp('_internal.previous')) then
    { The computer stopped during an installation: what it had begun to copy is worth nothing. }
    DelTree(InApp('_internal'), True, True, True)
  else begin
    if not DirExists(InApp('_internal')) then
      exit;
    Attempts := 0;
    while not RenameFile(InApp('_internal'), InApp('_internal.previous')) do begin
      Attempts := Attempts + 1;
      if Attempts < 10 then
        Sleep(300)   { an antivirus can hold a file for a moment }
      else if SuppressibleMsgBox(CustomMessage('StillOpen'), mbError, MB_RETRYCANCEL, IDCANCEL) = IDCANCEL then
        Abort;
    end;
  end;
  SetAside := True;
  MoveFile('{#AppExeName}', InApp(''), InApp('_internal.previous\'));
end;

procedure GivePreviousVersionBack;
begin
  DelTree(InApp('_internal'), True, True, True);
  if FileExists(InApp('_internal.previous\{#AppExeName}')) then
    DeleteFile(InApp('{#AppExeName}'));
  MoveFile('{#AppExeName}', InApp('_internal.previous\'), InApp(''));
  RenameFile(InApp('_internal.previous'), InApp('_internal'));
end;

{ What a public installer does not have. }
procedure KeepPrivateFiles;
begin
  MoveFile('manifest.private.json', InApp('_internal.previous\'), InApp('_internal\'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    SetPreviousVersionAside
  else if (CurStep = ssPostInstall) and SetAside then begin
    KeepPrivateFiles;
    SetAside := False;
    { Under another name first: a file still in use only makes the deletion wait for the next update. }
    RenameFile(InApp('_internal.previous'), InApp('_internal.old'));
    DelTree(InApp('_internal.old'), True, True, True);
  end;
end;

procedure DeinitializeSetup;
begin
  if SetAside then
    GivePreviousVersionBack;
end;

#ifndef Internal
{ Before 4.5.0 every version was internal, with its private values in manifest.json. The number does not tell:
  they started again from 1.0.0. }
function InitializeSetup: Boolean;
var
  Key, Folder: String;
  Manifest: AnsiString;
begin
  Result := True;
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B6D81C7-0D1A-4B30-9C6D-77D7F7B4B0A1}}_is1';
  if RegQueryStringValue(HKA, Key, 'InstallLocation', Folder) then
    if (LoadStringFromFile(AddBackslash(Folder) + 'manifest.json', Manifest) or LoadStringFromFile(AddBackslash(Folder) + '_internal\manifest.json', Manifest))
      and (Pos('update_manifest_url', String(Manifest)) > 0) then
      Result := SuppressibleMsgBox(CustomMessage('InternalVersion'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
end;
#endif
