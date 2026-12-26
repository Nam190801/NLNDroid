; Script Inno Setup 6 dong goi NLNDroid cho Windows x64
; Tac gia: Nguyen Nam | Giay phep: GNU GPL v3.0

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef MyAppWinVersion
  #define MyAppWinVersion "1.0.0.0"
#endif
#ifndef MyAppURL
  #define MyAppURL "https://github.com"
#endif

#define MyAppName "NLNDroid"
#define MyAppPublisher "Nguyen Nam"
#define MyAppCopyright "© 2026 Nguyen Nam"
#define MyAppExeName "NLNDroid.exe"

[Setup]
AppId={{A84C2E91-5F3B-4D72-9E18-C2F7B6D91026}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
AppCopyright={#MyAppCopyright}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=LICENSE_VI.txt
OutputDir=..\dist-release
OutputBaseFilename=NLNDroid-Setup-{#MyAppVersion}
SetupIconFile=..\NLNDroid.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#MyAppWinVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Trình cài đặt NLNDroid cho Windows
VersionInfoCopyright={#MyAppCopyright}
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Default.isl,Vietnamese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist-release\NLNDroid.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "NLNDroid - Trình quản lý máy ảo Android 14 ({#MyAppCopyright})"
Name: "{autoprograms}\{#MyAppName}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Comment: "Gỡ cài đặt NLNDroid"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; Comment: "NLNDroid - Trình quản lý máy ảo Android 14 ({#MyAppCopyright})"

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--auto-setup"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Parameters: "--auto-setup"; Flags: nowait skipifnotsilent; Check: ShouldLaunchAfterSilentUpdate

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM NLNDroid.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(600);
end;

function ShouldLaunchAfterSilentUpdate: Boolean;
begin
  Result := ExpandConstant('{param:LAUNCHAFTERUPDATE|0}') <> '0';
  if not Result then
    Result := Pos('/LAUNCHAFTERUPDATE', Uppercase(GetCmdTail)) > 0;
end;
