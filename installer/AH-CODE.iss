; ============================================================================
;  مثبّت برنامج AH-CODE HR (برنامج الموارد البشرية) — Inno Setup 6
;  منقول من مثبّت برنامج أحمد نور (E:\PostGre\AhmedNour) بالسلوك نفسه، لكنّه **برنامج مستقلّ** عنه: AppId مختلف
;  ومجلّد تثبيت ومجلّد بيانات (AHCODE_HR) وملف تشغيل (AH-CODE-HR.exe) خاصّة به، فيُثبَّت البرنامجان معًا على الجهاز نفسه.
;
;  البناء:  python tools/build_installer.py   (يبني ملف exe ثم يصدر release\AH-CODE-HR-Setup-<الإصدار>.exe)
;
;  ما يفعله المثبّت:
;   * ينسخ البرنامج بكلّ مكتبّاته ومحرّك الطباعة (حزمة PyInstaller) — فلا يحتاج الجهاز إلى بايثون ولا إلى أيّ تثبيت يدويّ؛
;   * يسأل عن اتصال قاعدة البيانات (القيم الافتراضية: localhost · 5432 · HrEmarats · postgres) ويحفظه مشفَّرًا بـDPAPI
;     في %ProgramData%\AHCODE_HR\connection.json — **من إدخال من يثبّت، لا من ملفّ داخل المثبّت**؛
;   * على الجهاز الرئيسي (localhost): إن كان الخادم يعمل والقاعدة غير موجودة أنشأها؛ وتُنفَّذ سكريبتات الهيكل
;     تلقائيًّا عند أوّل فتح للبرنامج؛
;   * على أجهزة الشبكة: يُكتب عنوان الجهاز الرئيسي فقط (ولا يُنشأ شيء على الخادم البعيد)؛
;   * اختصار سطح المكتب «HR AHCODE» (قرار المستخدم) بأيقونة أحمد نور، واختصار قائمة ابدأ، وإزالة التثبيت؛
;   * النسخ الاحتياطي (منقول من HrGAD، 2026-12-03): صفحة «مجلّد النسخ الاحتياطي» — المجلّد المختار يصير مجلّد
;     **كلّ** النسخ على هذا الجهاز (اليدوية والتلقائية والنسخة قبل التحديث)، ويُحفظ في backup_settings.json؛
;     وأدوات PostgreSQL 18 (pg_dump / pg_restore / psql) في {app}\pgtools لأجهزة الشبكة التي ليس عليها PostgreSQL؛
;     **وقبل التحديث فوق قاعدة فيها بيانات تُؤخذ نسخة كاملة (.dump) ويُتحقَّق منها — وإن فشلت لا يُفتح البرنامج**؛
;     **ومجلّد النسخ يُختار مرّة واحدة** (قرار المستخدم 2026-12-03): الصفحة تظهر في أوّل تثبيت فقط، والتحديث لا يسأل
;     عنه ولا يغيّره (يُغيَّر من البرنامج: شاشة النسخ الاحتياطي ← «تغيير مجلّد النسخ»)، إلا بـ /BACKUPDIR= صراحةً؛
;   * ولا يضمّ خادم PostgreSQL ولا أيّ بيانات ولا ملف أكسس ولا كلمة مرور.
;
;  التثبيت الصامت (اختياري):
;   AH-CODE-HR-Setup-1.0.0.exe /VERYSILENT /DBHOST=192.168.1.10 /DBPORT=5432 /DBNAME=HrEmarats /DBUSER=postgres /DBPASSWORD=...
;                           [/BACKUPDIR=D:\HR-Backups]
;  وإعادة سؤال الاتصال فوق تثبيت قديم (يتخطّاه المثبّت افتراضيًّا ليُبقي الإعداد):  AH-CODE-HR-Setup-1.0.0.exe /RECONFIGURE=1
; ============================================================================

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName      "AH-CODE HR"
#define MyAppExeName   "AH-CODE-HR.exe"
#define MyShortcutName "HR AHCODE"
#define MyDataDirName  "AHCODE_HR"
#define MyBuildDir     "..\build\exe\dist\AH-CODE-HR"
#define MyPgToolsDir   "..\build\pgtools"

[Setup]
; AppId خاصّ ببرنامج الموارد البشرية — **لا يُنسخ من أحمد نور أبدًا** (لو تطابقا لكتب كلٌّ منهما فوق الآخر)
AppId={{703C53AA-A981-4E51-B761-5D0F4EC65E51}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=AH-CODE HR
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=AH-CODE-HR-Setup-{#MyAppVersion}
SetupIconFile=..\app\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/normal
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
WizardStyle=modern
WizardSizePercent=105,135
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
arabic.DbTitle=اتصال قاعدة البيانات
arabic.DbDesc=PostgreSQL الذي يستخدمه البرنامج
arabic.DbNote=على الجهاز الرئيسي (الذي عليه PostgreSQL) اترك العنوان localhost.%nعلى أجهزة الشبكة اكتب عنوان IP للجهاز الرئيسي.%nتُحفظ القيم (وكلمة المرور مشفّرة) ويمكن تعديلها لاحقًا من شاشة إعداد الاتصال في البرنامج.
arabic.DbHost=عنوان الخادم (IP / اسم الجهاز):
arabic.DbPort=المنفذ (Port):
arabic.DbName=اسم قاعدة البيانات:
arabic.DbUser=اسم المستخدم:
arabic.DbPassword=كلمة المرور:
arabic.TaskFirewall=فتح المنفذ في جدار حماية ويندوز (للجهاز الرئيسي الذي ستتصل به أجهزة الشبكة)
arabic.GroupNetwork=تهيئة الشبكة:
arabic.ErrHost=اكتب عنوان الخادم.
arabic.ErrPort=يجب أن يكون المنفذ رقمًا بين 1 و65535.
arabic.ErrDb=اكتب اسم قاعدة البيانات.
arabic.ErrUser=اكتب اسم المستخدم.
arabic.AskEmptyPassword=كلمة المرور فارغة، وعادةً يرفض PostgreSQL الاتصال بدونها.%n%nهل تريد المتابعة بدون كلمة مرور؟
arabic.ConnOk=تمّ الاتصال بقاعدة البيانات «%1» بنجاح.
arabic.ConnCreated=أُنشئت قاعدة البيانات «%1» على هذا الجهاز وتمّ الاتصال بها بنجاح.
arabic.ConnUnreachable=لم يتمكّن المثبّت من الوصول إلى الخادم %1:%2.%n%nتمّ تثبيت البرنامج وحفظ الإعدادات. تأكّد أنّ PostgreSQL يعمل (وعلى أجهزة الشبكة: أنّ العنوان صحيح والمنفذ مفتوح)، وإلا فستظهر شاشة إعداد الاتصال عند فتح البرنامج لتعديلها.
arabic.ConnAuth=بيانات الدخول إلى قاعدة البيانات غير صحيحة (اسم المستخدم أو كلمة المرور).%n%nتمّ تثبيت البرنامج. ستظهر شاشة إعداد الاتصال عند فتحه لتصحيح البيانات.
arabic.ConnMissing=الخادم يعمل لكنّ قاعدة البيانات «%1» غير موجودة عليه.%n%nتمّ تثبيت البرنامج. أنشئ القاعدة على الجهاز الرئيسي أو صحّح الاسم من شاشة إعداد الاتصال عند فتح البرنامج.
arabic.ConnOther=تعذّر التحقّق من الاتصال بقاعدة البيانات.%n%nتمّ تثبيت البرنامج. ستظهر شاشة إعداد الاتصال عند فتحه.
arabic.ConnSaveFailed=تمّ تثبيت البرنامج لكن تعذّر حفظ ملف الاتصال. ستظهر شاشة إعداد الاتصال عند فتح البرنامج.
arabic.ReadyDb=اتصال قاعدة البيانات:
arabic.ReadyDbKeep=سيُبقى إعداد الاتصال الحالي في هذا الجهاز دون تغيير.
arabic.AskRemoveConfig=هل تريد حذف إعدادات الاتصال المحفوظة أيضًا؟%n%n(ببيانات القاعدة نفسها لا يحدث أيّ شيء — هي على الخادم).
arabic.LaunchApp=تشغيل البرنامج الآن
arabic.BackupTitle=مجلّد النسخ الاحتياطي
arabic.BackupDesc=أين تُحفظ النسخ الاحتياطية لقاعدة البيانات؟
arabic.BackupNote=كلّ النسخ الاحتياطية على هذا الجهاز تُحفظ في المجلّد أدناه: النسخة التي تُؤخذ قبل التحديث (إن كانت في القاعدة بيانات)، والنسخ اليدوية، والنسخ التلقائية عند فتح البرنامج وإغلاقه.%nويفتحه زرّ «فتح مجلّد النسخ» في البرنامج.%nيمكن اختيار قرص آخر أو قرص USB أو مجلّد على الشبكة (اكتبه \\الجهاز\المجلّد لا حرف قرص مرتبط).
arabic.BackupLabel=مجلّد النسخ:
arabic.ErrBackupEmpty=اختر مجلّد النسخ الاحتياطي.
arabic.ErrBackupDir=لا يمكن حفظ النسخ في هذا المجلّد:%n%1%n%nاختر مجلّدًا موجودًا أو يمكن إنشاؤه وتستطيع الكتابة فيه (ولمجلّد الشبكة اكتب \\الجهاز\المجلّد).
arabic.ReadyBackup=مجلّد النسخ الاحتياطي (قبل التحديث + اليدوية + التلقائية):
arabic.ReadyBackupKeep=يبقى مجلّد النسخ الذي اخترته من قبل (يُغيَّر من البرنامج: شاشة النسخ الاحتياطي).
arabic.BackupShortcut=مجلّد النسخ الاحتياطي
arabic.BackupTaken=أُخذت نسخة احتياطية من قاعدة البيانات قبل التحديث:%n%1
arabic.BackupFailedMsg=فشلت النسخة الاحتياطية قبل التحديث.%n%n%1%n%nلم يتغيّر شيء في قاعدة البيانات، ولن يُفتح البرنامج الآن: البرنامج الجديد يحدّث هيكل القاعدة عند أوّل فتح. خذ نسخة احتياطية من القاعدة أوّلًا (pgAdmin ← Backup) ثم أعد تشغيل هذا المثبّت.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "firewall"; Description: "{cm:TaskFirewall}"; GroupDescription: "{cm:GroupNetwork}"; Flags: unchecked

[Dirs]
; مجلّد ملف الاتصال العامّ للجهاز: يكتب فيه أيّ مستخدم (حتى يحفظ تعديل الاتصال من شاشة الإعداد دون صلاحيات مدير)
Name: "{commonappdata}\{#MyDataDirName}"; Permissions: users-modify
; مجلّد النسخ الافتراضي (يكتب فيه البرنامج النسخ اليدوية والتلقائية) — يبقى بعد إزالة البرنامج
Name: "{commonappdata}\{#MyDataDirName}\Backups"; Permissions: users-modify; Flags: uninsneveruninstall

[Files]
Source: "{#MyBuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MyPgToolsDir}\*"; DestDir: "{app}\pgtools"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README_AR.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\{#MyShortcutName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\app\assets\app_icon_desktop.ico"; Tasks: desktopicon
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\app\assets\app_icon_desktop.ico"
Name: "{group}\دليل التشغيل"; Filename: "{app}\README_AR.txt"
; يفتح مجلّد النسخ **الحالي** دائمًا (حتى لو غُيِّر من البرنامج بعد التثبيت)
Name: "{group}\{cm:BackupShortcut}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--open-backups"; IconFilename: "{sys}\shell32.dll"; IconIndex: 4
Name: "{group}\إزالة {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent; Check: CanLaunchProgram

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""AH-CODE HR PostgreSQL"""; Flags: runhidden; RunOnceId: "DelFirewallRule"

[Code]
var
  DbPage: TInputQueryWizardPage;
  BackupPage: TInputDirWizardPage;
  ExistingConfig: Boolean;
  BackupFailed: Boolean;
  BackupChosen: Boolean;

function BackupSettingsFile: String;
begin
  Result := ExpandConstant('{commonappdata}\{#MyDataDirName}\backup_settings.json');
end;

{ هل اختير مجلّد النسخ من قبل (في تثبيت سابق أو من البرنامج)؟ — يُختار مرّة واحدة فقط }
function BackupDirAlreadyChosen: Boolean;
var
  Txt: AnsiString;
begin
  Result := LoadStringFromFile(BackupSettingsFile, Txt) and (Pos('"backup_dir"', String(Txt)) > 0);
end;

function AskBackupDir: Boolean;
begin
  Result := (not BackupChosen) or (ExpandConstant('{param:BACKUPDIR|}') <> '');
end;

{ لا يُعرض «تشغيل البرنامج الآن» إن فشلت النسخة قبل التحديث: البرنامج الجديد يحدّث القاعدة عند أوّل فتح }
function CanLaunchProgram: Boolean;
begin
  Result := not BackupFailed;
end;

function DefaultBackupDir: String;
begin
  Result := ExpandConstant('{commonappdata}\{#MyDataDirName}\Backups');
end;

{ المجلّد المختار في صفحة «مجلّد النسخ الاحتياطي» (ويستعمله اختصار قائمة ابدأ أيضًا) }
function GetBackupDir(Param: String): String;
begin
  if BackupPage = nil then
    Result := DefaultBackupDir
  else
    Result := RemoveBackslashUnlessRoot(Trim(BackupPage.Values[0]));
  if Result = '' then
    Result := DefaultBackupDir;
end;

{ النسخة قبل التحديث تُكتب بعد نسخ الملفّات: نتحقّق الآن أنّ المجلّد يمكن إنشاؤه والكتابة فيه }
function BackupDirIsWritable(const Dir: String): Boolean;
var
  Created: Boolean;
  TestFile: String;
begin
  Created := not DirExists(Dir);
  Result := ForceDirectories(Dir);
  if not Result then Exit;
  TestFile := AddBackslash(Dir) + 'ahcode_write_test.tmp';
  Result := SaveStringToFile(TestFile, 'ok', False);
  DeleteFile(TestFile);
  if Created then
    RemoveDir(Dir);
end;

function ConfigFile: String;
begin
  Result := ExpandConstant('{commonappdata}\{#MyDataDirName}\connection.json');
end;

{ هل طُلب إعداد الاتصال صراحةً: بقيمة من سطر الأوامر (تثبيت صامت)، أو بـ /RECONFIGURE=1 لإعادة السؤال فوق تثبيت قديم؟ }
function HasCmdDb: Boolean;
begin
  Result := (ExpandConstant('{param:DBHOST|}') <> '') or (ExpandConstant('{param:RECONFIGURE|}') <> '');
end;

procedure InitializeWizard;
begin
  ExistingConfig := FileExists(ConfigFile);
  BackupChosen := BackupDirAlreadyChosen;
  DbPage := CreateInputQueryPage(wpSelectTasks, CustomMessage('DbTitle'), CustomMessage('DbDesc'), CustomMessage('DbNote'));
  DbPage.Add(CustomMessage('DbHost'), False);
  DbPage.Add(CustomMessage('DbPort'), False);
  DbPage.Add(CustomMessage('DbName'), False);
  DbPage.Add(CustomMessage('DbUser'), False);
  DbPage.Add(CustomMessage('DbPassword'), True);
  DbPage.Values[0] := ExpandConstant('{param:DBHOST|localhost}');
  DbPage.Values[1] := ExpandConstant('{param:DBPORT|5432}');
  DbPage.Values[2] := ExpandConstant('{param:DBNAME|HrEmarats}');
  DbPage.Values[3] := ExpandConstant('{param:DBUSER|postgres}');
  DbPage.Values[4] := ExpandConstant('{param:DBPASSWORD|}');

  BackupPage := CreateInputDirPage(DbPage.ID, CustomMessage('BackupTitle'), CustomMessage('BackupDesc'),
                                   CustomMessage('BackupNote'), False, '');
  BackupPage.Add(CustomMessage('BackupLabel'));
  BackupPage.Values[0] := ExpandConstant('{param:BACKUPDIR|' + GetPreviousData('BackupDir', DefaultBackupDir) + '}');
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  if AskBackupDir then
    SetPreviousData(PreviousDataKey, 'BackupDir', GetBackupDir(''));
end;

{ عند الترقية فوق تثبيت سابق: لا نسأل مرّة أخرى ولا نمسّ ملف الاتصال الموجود }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := ((PageID = DbPage.ID) and ExistingConfig and (not HasCmdDb)) or
            ((PageID = BackupPage.ID) and (not AskBackupDir));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Port: Integer;
begin
  Result := True;
  if CurPageID = DbPage.ID then
  begin
    Port := StrToIntDef(Trim(DbPage.Values[1]), 0);
    if Trim(DbPage.Values[0]) = '' then
    begin
      MsgBox(CustomMessage('ErrHost'), mbError, MB_OK);
      Result := False;
    end
    else if (Port < 1) or (Port > 65535) then
    begin
      MsgBox(CustomMessage('ErrPort'), mbError, MB_OK);
      Result := False;
    end
    else if Trim(DbPage.Values[2]) = '' then
    begin
      MsgBox(CustomMessage('ErrDb'), mbError, MB_OK);
      Result := False;
    end
    else if Trim(DbPage.Values[3]) = '' then
    begin
      MsgBox(CustomMessage('ErrUser'), mbError, MB_OK);
      Result := False;
    end
    else if DbPage.Values[4] = '' then
      Result := SuppressibleMsgBox(CustomMessage('AskEmptyPassword'), mbConfirmation, MB_YESNO, IDYES) = IDYES;
  end;
  if Result and (CurPageID = BackupPage.ID) then
  begin
    if Trim(BackupPage.Values[0]) = '' then
    begin
      MsgBox(CustomMessage('ErrBackupEmpty'), mbError, MB_OK);
      Result := False;
    end
    else if not BackupDirIsWritable(GetBackupDir('')) then
    begin
      MsgBox(FmtMessage(CustomMessage('ErrBackupDir'), [GetBackupDir('')]), mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine;
  if MemoTasksInfo <> '' then
    Result := Result + MemoTasksInfo + NewLine + NewLine;
  Result := Result + CustomMessage('ReadyDb') + NewLine;
  if ExistingConfig and (not HasCmdDb) then
    Result := Result + Space + CustomMessage('ReadyDbKeep')
  else
    Result := Result + Space + Trim(DbPage.Values[0]) + ':' + Trim(DbPage.Values[1]) + NewLine +
              Space + Trim(DbPage.Values[2]) + NewLine +
              Space + Trim(DbPage.Values[3]);
  Result := Result + NewLine + NewLine + CustomMessage('ReadyBackup') + NewLine + Space;
  if AskBackupDir then
    Result := Result + GetBackupDir('')
  else
    Result := Result + CustomMessage('ReadyBackupKeep');
end;

{ سطر النتيجة الذي يكتبه AH-CODE-HR.exe (مسار النسخة قبل التحديث أو سبب فشلها) }
function ReadResult(const ResFile: String): String;
var
  Txt: AnsiString;
begin
  Txt := '';
  if LoadStringFromFile(ResFile, Txt) then
    Result := Trim(UTF8Decode(Txt))
  else
    Result := '';
  DeleteFile(ResFile);
end;

{ نتيجة النسخة قبل التحديث: الرمز 4 = فشلت (رسالة حرجة ولا يُفتح البرنامج) }
procedure ReportBackup(Rc: Integer; const ResText: String);
begin
  if Rc = 4 then
  begin
    BackupFailed := True;
    SuppressibleMsgBox(FmtMessage(CustomMessage('BackupFailedMsg'), [ResText]), mbCriticalError, MB_OK, IDOK);
  end
  else if ResText <> '' then
    SuppressibleMsgBox(FmtMessage(CustomMessage('BackupTaken'), [ResText]), mbInformation, MB_OK, IDOK);
end;

{ مجلّد النسخ يُمرَّر فقط حين اختير في هذا التثبيت؛ وإلا تُؤخذ النسخة قبل التحديث في المجلّد الحالي للبرنامج }
function BackupParams(const ResFile: String): String;
begin
  Result := ' --pgbin "' + ExpandConstant('{app}\pgtools') + '" --result "' + ResFile + '"';
  if AskBackupDir then
    Result := ' --backup-dir "' + GetBackupDir('') + '"' + Result;
end;

{ الترقية فوق تثبيت قديم (لا يُسأل عن الاتصال): يسجّل مجلّد النسخ ويأخذ النسخة قبل التحديث بملف الاتصال الموجود }
procedure PrepareUpdate;
var
  ResFile: String;
  Rc: Integer;
begin
  ResFile := ExpandConstant('{tmp}\ahc_result.txt');
  if not Exec(ExpandConstant('{app}\{#MyAppExeName}'), '--prepare-update' + BackupParams(ResFile), '', SW_HIDE,
              ewWaitUntilTerminated, Rc) then
    Rc := 13;
  ReportBackup(Rc, ReadResult(ResFile));
end;

{ يكتب ملف الاتصال (وكلمة المرور فيه مشفّرة) ويختبره، وعلى الجهاز الرئيسي ينشئ القاعدة إن لم تكن موجودة. }
procedure ConfigureConnection;
var
  PwdFile, ResFile, ResText, Params, Msg: String;
  Rc: Integer;
begin
  PwdFile := ExpandConstant('{tmp}\ahc_conn.tmp');
  ResFile := ExpandConstant('{tmp}\ahc_result.txt');
  if not SaveStringsToUTF8File(PwdFile, [DbPage.Values[4]], False) then
    Exit;
  try
    Params := '--setup-connection --host "' + Trim(DbPage.Values[0]) + '" --port ' + Trim(DbPage.Values[1]) +
              ' --db "' + Trim(DbPage.Values[2]) + '" --user "' + Trim(DbPage.Values[3]) +
              '" --password-file "' + PwdFile + '"' + BackupParams(ResFile);
    if not Exec(ExpandConstant('{app}\{#MyAppExeName}'), Params, '', SW_HIDE, ewWaitUntilTerminated, Rc) then
      Rc := 13;
  finally
    DeleteFile(PwdFile);
  end;
  ResText := ReadResult(ResFile);
  if Rc = 4 then
  begin
    ReportBackup(Rc, ResText);
    Exit;
  end;

  case Rc of
    0:  Msg := FmtMessage(CustomMessage('ConnOk'), [Trim(DbPage.Values[2])]);
    1:  Msg := FmtMessage(CustomMessage('ConnCreated'), [Trim(DbPage.Values[2])]);
    10: Msg := FmtMessage(CustomMessage('ConnUnreachable'), [Trim(DbPage.Values[0]), Trim(DbPage.Values[1])]);
    11: Msg := CustomMessage('ConnAuth');
    12: Msg := FmtMessage(CustomMessage('ConnMissing'), [Trim(DbPage.Values[2])]);
    3:  Msg := CustomMessage('ConnSaveFailed');
  else
    Msg := CustomMessage('ConnOther');
  end;
  if (Rc = 0) or (Rc = 1) then
    SuppressibleMsgBox(Msg, mbInformation, MB_OK, IDOK)
  else
    SuppressibleMsgBox(Msg, mbError, MB_OK, IDOK);
  ReportBackup(Rc, ResText);
end;

procedure OpenFirewall;
var
  Rc: Integer;
begin
  Exec(ExpandConstant('{sys}\netsh.exe'),
       'advfirewall firewall add rule name="AH-CODE HR PostgreSQL" dir=in action=allow protocol=TCP localport=' + Trim(DbPage.Values[1]),
       '', SW_HIDE, ewWaitUntilTerminated, Rc);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    if WizardIsTaskSelected('firewall') then
      OpenFirewall;
    if AskBackupDir then
      ForceDirectories(GetBackupDir(''));   { يفتحه اختصار «مجلّد النسخ الاحتياطي» حتى قبل أوّل نسخة }
    if (not ExistingConfig) or HasCmdDb then
      ConfigureConnection
    else
      PrepareUpdate;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { لا يُحذف ملف الاتصال إلا إذا وافق المستخدم صراحةً في إزالة تفاعليّة؛ وفي الإزالة الصامتة يبقى دائمًا }
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    if FileExists(ConfigFile) then
      if MsgBox(CustomMessage('AskRemoveConfig'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DeleteFile(ConfigFile);
end;
