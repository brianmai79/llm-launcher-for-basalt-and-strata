; Lo compila build.py, che prepara la cartella Source e passa Version, Source e Output.
#define Name "LLM Launcher for Basalt and Strata"

[Setup]
AppId={{6B0E3F0B-5C0D-4B57-9B51-0E1D7B2C9A48}
AppName={#Name}
AppVersion={#Version}
AppPublisher=brianmai79
AppPublisherURL=https://github.com/brianmai79/llm-launcher-for-basalt-and-strata
AppSupportURL=https://github.com/brianmai79/llm-launcher-for-basalt-and-strata/issues
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\{#Name}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
DisableProgramGroupPage=yes
CloseApplications=no
WizardStyle=modern
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName={#Name}
Compression=lzma2/max
SolidCompression=yes
OutputDir={#Output}
OutputBaseFilename=LLM-Launcher-{#Version}-windows-x64-setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[CustomMessages]
en.CheckTitle=What this PC has
it.CheckTitle=Cosa c'è su questo PC
en.CheckText=The launcher is installed. Anything missing here can be added later.
it.CheckText=Il launcher è installato. Quello che manca si può aggiungere anche dopo.
en.CheckFailed=The check did not run. The README on GitHub lists what the launcher needs.
it.CheckFailed=Il controllo non è partito. Il README su GitHub elenca cosa serve al launcher.
en.Busy=The launcher is still working on something, such as a download or a test. Wait until it finishes, or cancel it in the launcher window, then try again. If you opened it as administrator, close it yourself.
it.Busy=Il launcher sta ancora lavorando, per esempio a un download o a una prova. Aspetta che finisca, o annulla dalla sua finestra, e riprova. Se l'hai aperto come amministratore, chiudilo tu.
en.Taken=This folder already contains files that are not from the launcher, and the installation would delete them. Choose another folder.
it.Taken=In questa cartella ci sono già file che non sono del launcher e l'installazione li cancellerebbe. Scegli un'altra cartella.
en.DeleteData=Do you also want to delete the settings, the test history and the saved Strata API key?%n%nDownloaded models and the engines stay on the PC either way. The settings written for Codex, OpenCode and Pi stay too, including the copy of the key each of them has.
it.DeleteData=Vuoi cancellare anche le impostazioni, lo storico delle prove e la chiave API di Strata salvata?%n%nI modelli scaricati e i motori restano comunque sul PC. Restano anche le impostazioni scritte per Codex, OpenCode e Pi, con la copia della chiave che ognuno ha.
en.StateOk=OK
it.StateOk=OK
en.StateMaybe=Optional
it.StateMaybe=Facoltativo
en.StateNo=Missing
it.StateNo=Manca

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

; I file di una versione precedente che non esistono piu'. Impostazioni e storico stanno in app\data e non si toccano.
[InstallDelete]
Type: files; Name: "{app}\app\*.py"
Type: filesandordirs; Name: "{app}\app\web"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launcher.py"""; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\icon.ico"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launcher.py"""; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launcher.py"""; WorkingDir: "{%USERPROFILE}"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: postinstall nowait skipifsilent
; Aggiornamento chiesto dalla pagina del launcher, che e' ancora aperta e si ricarica da sola
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\launcher.py"" --no-window --port={param:riapri|0}"; WorkingDir: "{%USERPROFILE}"; Flags: nowait; Check: Reopen

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app\__pycache__"
Type: dirifempty; Name: "{app}\app"
Type: dirifempty; Name: "{app}"

[Code]
var
  CheckPage: TWizardPage;
  Targets: array of String;

{ Falso se il launcher installato sta lavorando. Una copia aperta da un'altra cartella non si tocca. }
function CloseLauncher(How: String): Boolean;
var
  Code: Integer;
begin
  Result := True;
  if FileExists(ExpandConstant('{app}\python\python.exe')) and FileExists(ExpandConstant('{app}\app\launcher.py')) then
    if Exec(ExpandConstant('{app}\python\python.exe'), ExpandConstant('"{app}\app\launcher.py" ' + How), '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Result := Code <> 2;
end;

{ Vero se qui c'e' gia' qualcosa che non e' del launcher e che [InstallDelete] o la rimozione cancellerebbero }
function Taken: Boolean;
var
  Base: String;
  Found: TFindRec;
begin
  Base := ExpandConstant('{app}');
  Result := False;
  if FileExists(Base + '\unins000.exe') and FileExists(Base + '\app\launcher.py') then
    Exit;
  Result := DirExists(Base + '\python') or DirExists(Base + '\app\web')
    or (DirExists(Base + '\app\data') and not FileExists(Base + '\app\data\settings.json'));
  if not Result and FindFirst(Base + '\app\*.py', Found) then
  begin
    FindClose(Found);
    Result := True;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if Taken then
    Result := CustomMessage('Taken')
  else if not CloseLauncher('--close') then
    Result := CustomMessage('Busy');
end;

function Reopen: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:riapri|0}') <> '0');
end;

function InitializeUninstall: Boolean;
begin
  Result := CloseLauncher('--close');
  if not Result then
    SuppressibleMsgBox(CustomMessage('Busy'), mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  Data := ExpandConstant('{app}\app\data');
  if Step = usUninstall then { dopo la conferma: spegne il modello e rimette le configurazioni di Codex, OpenCode e Pi }
    CloseLauncher('--remove');
  if (Step = usUninstall) and DirExists(Data) then
    if SuppressibleMsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(Data, True, True, True);
end;

procedure InitializeWizard;
begin
  CheckPage := CreateCustomPage(wpInstalling, CustomMessage('CheckTitle'), CustomMessage('CheckText'));
end;

procedure ButtonClick(Sender: TObject);
var
  Target: String;
  Code: Integer;
begin
  Target := Targets[TNewButton(Sender).Tag];
  if Target = 'uv' then
    { finestra visibile: le condizioni di winget le accetta chi installa }
    Exec(ExpandConstant('{cmd}'), '/c winget install --id astral-sh.uv --exact --source winget & pause', '', SW_SHOWNORMAL, ewNoWait, Code)
  else
    ShellExec('open', Target, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

function NextField(var Line: String): String;
var
  At: Integer;
begin
  At := Pos(#9, Line);
  if At = 0 then
    At := Length(Line) + 1;
  Result := Copy(Line, 1, At - 1);
  Delete(Line, 1, At);
end;

function AddText(Caption: String; Left, Top, Width: Integer; Bold: Boolean): TNewStaticText;
begin
  Result := TNewStaticText.Create(CheckPage);
  Result.Parent := CheckPage.Surface;
  Result.AutoSize := False;
  Result.WordWrap := True;
  Result.Left := Left;
  Result.Top := Top;
  Result.Width := Width;
  if Bold then
    Result.Font.Style := [fsBold];
  Result.Caption := Caption;
  Result.AdjustHeight;
end;

procedure ShowChecks;
var
  Lines: TArrayOfString;
  Report, Line, State, Name, Text, Caption: String;
  Code, I, Top, ButtonWidth: Integer;
  Mark: TNewStaticText;
  Button: TNewButton;
begin
  Report := ExpandConstant('{tmp}\check.txt');
  if not Exec(ExpandConstant('{app}\python\python.exe'), ExpandConstant('"{app}\app\prerequisites.py" {language} "') + Report + '"', '', SW_HIDE, ewWaitUntilTerminated, Code)
    or (Code <> 0) or not LoadStringsFromFile(Report, Lines) then
  begin
    AddText(CustomMessage('CheckFailed'), 0, 0, CheckPage.SurfaceWidth, False);
    Exit;
  end;
  SetArrayLength(Targets, GetArrayLength(Lines));
  ButtonWidth := ScaleX(84);
  Top := 0;
  for I := 0 to GetArrayLength(Lines) - 1 do
  begin
    Line := Lines[I];
    State := NextField(Line);
    Name := NextField(Line);
    Text := NextField(Line);
    Caption := NextField(Line);
    Targets[I] := NextField(Line);
    if State = 'ok' then
      Mark := AddText(CustomMessage('StateOk'), 0, Top, ScaleX(74), True)
    else if State = 'forse' then
      Mark := AddText(CustomMessage('StateMaybe'), 0, Top, ScaleX(74), True)
    else
      Mark := AddText(CustomMessage('StateNo'), 0, Top, ScaleX(74), True);
    if State = 'ok' then
      Mark.Font.Color := $2E7D1B
    else if State = 'no' then
      Mark.Font.Color := $2020B0;
    AddText(Name, ScaleX(78), Top, ScaleX(92), True);
    AddText(Text, ScaleX(174), Top, CheckPage.SurfaceWidth - ScaleX(174) - ButtonWidth - ScaleX(8), False);
    if Caption <> '' then
    begin
      Button := TNewButton.Create(CheckPage);
      Button.Parent := CheckPage.Surface;
      Button.Left := CheckPage.SurfaceWidth - ButtonWidth;
      Button.Top := Top - ScaleY(3);
      Button.Width := ButtonWidth;
      Button.Height := ScaleY(23);
      Button.Caption := Caption;
      Button.Tag := I;
      Button.OnClick := @ButtonClick;
    end;
    Top := Top + ScaleY(43);
  end;
end;

procedure CurStepChanged(Step: TSetupStep);
var
  Settings: String;
begin
  if Step <> ssPostInstall then
    Exit;
  { la pagina si apre nella lingua scelta qui; una gia' scelta resta }
  Settings := ExpandConstant('{app}\app\data\settings.json');
  if not FileExists(Settings) and ForceDirectories(ExtractFileDir(Settings)) then
    SaveStringToFile(Settings, ExpandConstant('{{"lang": "{language}"}'), False);
  if not WizardSilent then
    ShowChecks;
end;
