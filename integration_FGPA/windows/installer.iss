; Файл в UTF-8 с BOM: без него Inno Setup прочитает русский текст как ANSI.
; Установщик агента BoardCast для Windows (Inno Setup 6).
; Собирается в .github/workflows/agent-windows.yml. Вручную, из корня репозитория, после PyInstaller
; (boardcast-agent.spec кладёт программу в dist\boardcast-agent):
;   iscc /DAppVersion=1.0.0 integration_FGPA\windows\installer.iss
; Установщик — в dist\boardcast-agent-setup-<версия>.exe.
;
; Что делает: спрашивает порт, IP сервера, кабель, камеру и путь к quartus_pgm.exe; пишет их в
; %ProgramData%\BoardCast\Agent\agent.env; разрешает порт в брандмауэре только для сервера
; (или для локальной сети); запускает агента при входе в Windows (ярлык в «Автозагрузке» —
; не служба: из служб Windows часто не даёт доступа к камере). Пока агент не привязан,
; при запуске он открывает в браузере страницу с кодом привязки.
; Quartus Programmer и драйвер USB-Blaster ставятся отдельно (это ПО Intel).
;
; Без вопросов, например на все компьютеры класса (значения по умолчанию — в скобках):
;   boardcast-agent-setup-1.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /SERVER=192.168.0.10
;     /PORT=9000 /CABLE="USB-Blaster [USB-0]" /CAMERA=0 /QUARTUS="C:\...\quartus_pgm.exe" (найдётся сам)

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppExe "boardcast-agent.exe"
#define DataDir "{commonappdata}\BoardCast\Agent"
#define FirewallRule "BoardCast Agent"

[Setup]
AppId={{6F3C9A52-1D4B-4E8A-9C27-B0A5D1E4F803}
AppName=Агент BoardCast
AppVersion={#AppVersion}
AppPublisher=BoardCast
DefaultDirName={autopf}\BoardCast Agent
DefaultGroupName=Агент BoardCast
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=boardcast-agent-setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName=Агент BoardCast
; агента останавливает PrepareToInstall: у него нет окна, Restart Manager его не закроет
CloseApplications=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "..\..\dist\boardcast-agent\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; агент работает от имени пользователя и пишет сюда ключ и журнал
Name: "{#DataDir}"; Permissions: users-modify

[INI]
Filename: "{app}\agent-page.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:{code:AgentPort}/"

[Icons]
Name: "{commonstartup}\Агент BoardCast"; Filename: "{app}\{#AppExe}"; Parameters: "--open"
Name: "{group}\Запустить агент"; Filename: "{app}\{#AppExe}"; Parameters: "--open"
Name: "{group}\Страница агента (код привязки)"; Filename: "{app}\agent-page.url"
Name: "{group}\Настройки и журнал"; Filename: "{#DataDir}"
Name: "{group}\Удалить агент"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--open"; Description: "Запустить агент и показать код привязки"; Flags: postinstall nowait runasoriginaluser

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#AppExe}"; Flags: runhidden; RunOnceId: "StopAgent"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#FirewallRule}"""; Flags: runhidden; RunOnceId: "DeleteFirewallRule"

[UninstallDelete]
; настройки, ключ и журнал: после удаления и новой установки стенд привязывается заново
Type: filesandordirs; Name: "{#DataDir}"
Type: files; Name: "{app}\agent-page.url"

[Code]
var
  SettingsPage: TInputQueryWizardPage;
  QuartusPage: TInputFileWizardPage;

{ quartus_pgm.exe в обычных местах установки Quartus; несколько — берём с большей версией }
function FindQuartus: String;
var
  Roots, Subs: TArrayOfString;
  I, J, K: Integer;
  F: TFindRec;
  Candidate: String;
begin
  Result := '';
  Candidate := GetEnv('QUARTUS_ROOTDIR');
  if (Candidate <> '') and FileExists(AddBackslash(Candidate) + 'bin64\quartus_pgm.exe') then
  begin
    Result := AddBackslash(Candidate) + 'bin64\quartus_pgm.exe';
    exit;
  end;
  SetArrayLength(Roots, 6);
  Roots[0] := 'intelFPGA';
  Roots[1] := 'intelFPGA_lite';
  Roots[2] := 'intelFPGA_pro';
  Roots[3] := 'intelFPGA_standard';
  Roots[4] := 'altera';
  Roots[5] := 'altera_lite';
  SetArrayLength(Subs, 4);
  Subs[0] := 'qprogrammer\bin64';
  Subs[1] := 'quartus\bin64';
  Subs[2] := 'qprogrammer\bin';
  Subs[3] := 'quartus\bin';
  for K := 0 to 1 do
    for I := 0 to GetArrayLength(Roots) - 1 do
    begin
      Candidate := Chr(Ord('C') + K) + ':\' + Roots[I];
      if FindFirst(Candidate + '\*', F) then
      try
        repeat
          if ((F.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) and (F.Name <> '.') and (F.Name <> '..') then
            for J := 0 to GetArrayLength(Subs) - 1 do
              if FileExists(Candidate + '\' + F.Name + '\' + Subs[J] + '\quartus_pgm.exe') and
                 (CompareText(Candidate + '\' + F.Name + '\' + Subs[J], ExtractFileDir(Result)) > 0) then
                Result := Candidate + '\' + F.Name + '\' + Subs[J] + '\quartus_pgm.exe';
        until not FindNext(F);
      finally
        FindClose(F);
      end;
    end;
  if (Result = '') and FileExists('D:\quartus\bin64\quartus_pgm.exe') then
    Result := 'D:\quartus\bin64\quartus_pgm.exe';
end;

function AgentPort(Param: String): String;
begin
  Result := Trim(SettingsPage.Values[0]);
end;

function ServerAddress: String;
begin
  Result := Trim(SettingsPage.Values[1]);
  StringChangeEx(Result, ' ', '', True);
end;

function CameraValue: String;
begin
  Result := Lowercase(Trim(SettingsPage.Values[3]));
  if Result = '' then
    Result := 'off';
end;

{ Значение поля: параметр командной строки /NAME=…, иначе ответ прошлой установки, иначе по умолчанию }
function Setting(const Param, Key, Default: String): String;
begin
  Result := ExpandConstant('{param:' + Param + '|' + #1 + '}');
  if Result = #1 then
    Result := GetPreviousData(Key, Default);
end;

procedure InitializeWizard;
begin
  SettingsPage := CreateInputQueryPage(wpSelectDir,
    'Настройки агента', 'Порт, сервер, программатор и камера',
    'Если к компьютеру подключена одна плата, можно оставить значения по умолчанию. ' +
    'Позже их можно поменять в файле agent.env (Пуск → Агент BoardCast → Настройки и журнал).');
  SettingsPage.Add('Порт агента (9000; у второй платы на этом компьютере — другой):', False);
  SettingsPage.Add('IP-адрес сервера BoardCast (пусто — принимать запросы со всей локальной сети):', False);
  SettingsPage.Add('Кабель (пусто — единственный подключённый; иначе, например, USB-Blaster [USB-0]):', False);
  SettingsPage.Add('Камера: номер (0 — первая, 1 — вторая) или off, если камеры нет:', False);
  SettingsPage.Values[0] := Setting('PORT', 'Port', '9000');
  SettingsPage.Values[1] := Setting('SERVER', 'Server', '');
  SettingsPage.Values[2] := Setting('CABLE', 'Cable', '');
  SettingsPage.Values[3] := Setting('CAMERA', 'Camera', '0');

  QuartusPage := CreateInputFilePage(SettingsPage.ID,
    'Quartus Programmer', 'Где находится quartus_pgm.exe',
    'Quartus Programmer и драйвер USB-Blaster устанавливаются отдельно, с сайта Intel ' +
    '(Quartus Prime Programmer and Tools). Если путь не найден сам, укажите файл quartus_pgm.exe ' +
    'в папке bin64 (или bin) установленного Quartus.');
  QuartusPage.Add('Путь к quartus_pgm.exe:', 'quartus_pgm.exe|quartus_pgm.exe|Программы (*.exe)|*.exe', '.exe');
  QuartusPage.Values[0] := Setting('QUARTUS', 'Quartus', '');
  if QuartusPage.Values[0] = '' then
    QuartusPage.Values[0] := FindQuartus;
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Port', AgentPort(''));
  SetPreviousData(PreviousDataKey, 'Server', ServerAddress);
  SetPreviousData(PreviousDataKey, 'Cable', Trim(SettingsPage.Values[2]));
  SetPreviousData(PreviousDataKey, 'Camera', CameraValue);
  SetPreviousData(PreviousDataKey, 'Quartus', Trim(QuartusPage.Values[0]));
end;

function IsDigits(const S: String): Boolean;
var
  I: Integer;
begin
  Result := S <> '';
  for I := 1 to Length(S) do
    if (S[I] < '0') or (S[I] > '9') then
      Result := False;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Port: Integer;
begin
  Result := True;
  if CurPageID = SettingsPage.ID then
  begin
    Port := StrToIntDef(AgentPort(''), 0);
    if (Port < 1024) or (Port > 65535) then
    begin
      SuppressibleMsgBox('Порт — число от 1024 до 65535, например 9000.', mbError, MB_OK, IDOK);
      Result := False;
    end
    else if (CameraValue <> 'off') and not IsDigits(CameraValue) then
    begin
      SuppressibleMsgBox('Камера — номер (0, 1, …) или off.', mbError, MB_OK, IDOK);
      Result := False;
    end;
  end
  else if CurPageID = QuartusPage.ID then
  begin
    if not FileExists(Trim(QuartusPage.Values[0])) then
      Result := SuppressibleMsgBox('Файл quartus_pgm.exe не найден. Без него агент не сможет прошивать плату.' + #13#10#13#10 +
        'Продолжить установку? Путь можно будет указать позже в agent.env.', mbConfirmation, MB_YESNO, IDYES) = IDYES;
  end;
end;

{ Обновление: старый агент держит файлы программы и порт }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;

procedure WriteConfig;
var
  Lines: TArrayOfString;
begin
  SetArrayLength(Lines, 8);
  Lines[0] := '# Настройки агента BoardCast. Записаны установщиком; после правки перезапустите агент';
  Lines[1] := '# (завершите boardcast-agent.exe в диспетчере задач, затем Пуск → Агент BoardCast → Запустить агент).';
  Lines[2] := 'AGENT_PORT=' + AgentPort('');
  Lines[3] := 'QUARTUS_PGM=' + Trim(QuartusPage.Values[0]);
  Lines[4] := 'CABLE=' + Trim(SettingsPage.Values[2]);
  Lines[5] := 'CAMERA_INDEX=' + CameraValue;
  Lines[6] := '# локальная страница с кодом привязки и проверкой программатора: только с этого компьютера';
  Lines[7] := 'LOCAL_UI=1';
  if not SaveStringsToUTF8File(ExpandConstant('{#DataDir}\agent.env'), Lines, False) then
    SuppressibleMsgBox('Не удалось записать настройки в ' + ExpandConstant('{#DataDir}\agent.env'), mbError, MB_OK, IDOK);
end;

procedure SetupFirewall;
var
  Code: Integer;
  Remote: String;
begin
  Exec(ExpandConstant('{sys}\netsh.exe'), 'advfirewall firewall delete rule name="{#FirewallRule}"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
  Remote := ServerAddress;
  if Remote = '' then
    Remote := 'LocalSubnet';
  if not Exec(ExpandConstant('{sys}\netsh.exe'),
      'advfirewall firewall add rule name="{#FirewallRule}" dir=in action=allow protocol=TCP' +
      ' localport=' + AgentPort('') + ' remoteip=' + Remote +
      ' program="' + ExpandConstant('{app}\{#AppExe}') + '" profile=any',
      '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    SuppressibleMsgBox('Не удалось открыть порт ' + AgentPort('') + ' в брандмауэре Windows (адрес сервера: ' + Remote + ').' + #13#10 +
      'Проверьте IP-адрес сервера или добавьте правило вручную, иначе сервер не достучится до агента.',
      mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WriteConfig;
    SetupFirewall;
  end;
end;
