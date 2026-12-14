; ============================================================================
; 工作台 V1.11.15 - Inno Setup 安装脚本
; ============================================================================
;
; 功能特性：
;   1. 完整安装版：内置 Python、Node.js 与企业微信命令行运行时，安装即用
;   2. 中文安装向导：欢迎页、安装前须知、选择安装路径、快捷方式、完成页
;   3. 无需管理员权限：默认安装到当前用户目录，也可自选本地可写目录
;   4. 升级覆盖安装保留个人数据（config.json/state.json/别名库/日报等）
;   5. 完整卸载支持：卸载前可将个人数据备份到桌面
;   6. 内部版：默认配置带真实 API Key/文档/群信息，并随包带上初始业务数据
;      与立案账号明文种子（首启导入后自删），换电脑安装即可直接使用
;
; 由 build_release.py 自动调用编译，版本号须与程序版本保持一致。
; ============================================================================

#define MyAppName "工作台"
#define MyAppVersion "1.11.15"
#define MyAppPublisher "众普"
#define MyAppExeName "start.bat"

[Setup]
; ----- 基本信息 -----
AppId={{7D2F4C61-9A3B-4E58-9F1C-2B6D8E4A5C70}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} V{#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableDirPage=no
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=..\dist
OutputBaseFilename=工作台_安装包_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupLogging=yes

; ----- 权限与平台 -----
; 程序运行期需要在自己的目录读写 config.json 等文件，故默认按当前用户安装，
; 避免装到 Program Files 后普通用户无权写配置。
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; ----- 图标与版本信息 -----
SetupIconFile=..\static\app.ico
UninstallDisplayIcon={app}\static\app.ico
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} 安装程序
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Messages]
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=即将安装 {#MyAppName} V{#MyAppVersion} 到您的计算机。%n%n程序已内置运行环境，安装完成后无需额外安装软件。建议在继续前关闭正在运行的旧版本。%n%n{#MyAppPublisher}
FinishedLabel=安装程序已在您的计算机上完成 {#MyAppName} 的安装。%n%n首次使用请用企业微信 App 扫码授权，并在“设置”中选择目标表格与工作文件夹。%n%n个人数据（配置、进度、别名库、日报）均保存在程序目录，升级安装不会清除。
SelectDirLabel3=安装程序将把 {#MyAppName} V{#MyAppVersion} 安装到以下文件夹。
SelectDirBrowseLabel=点击“下一步”继续；如需更改安装位置，请点击“浏览”。建议选择本地可写目录（如 D:\工作台）。

[Files]
; ----- 程序文件（含内置 Python / Node / 企微 CLI 运行时） -----
; config.json 为用户个人配置，不随安装包覆盖；由安装完成后的脚本按默认模板生成
; initial_data 存随包的初始业务数据，安装完成后按需复制，已存在的文件不覆盖
Source: "..\dist\工作台_v{#MyAppVersion}\*"; DestDir: "{app}"; \
  Flags: ignoreversion recursesubdirs createallsubdirs; \
  Excludes: "config.json,config.default.json,accounts.seed.json,__pycache__\*,*.pyc"

; ----- 立案账号明文种子：仅本机还没有账号库时落地，首次启动导入后程序自删 -----
Source: "..\dist\工作台_v{#MyAppVersion}\accounts.seed.json"; \
  DestDir: "{app}\court"; Flags: ignoreversion skipifsourcedoesntexist; \
  Check: NeedAccountsSeed

; ----- 首次安装使用的默认配置模板 -----
Source: "..\dist\工作台_v{#MyAppVersion}\config.default.json"; DestDir: "{app}"; \
  Flags: ignoreversion

; ----- 安装前须知 -----
Source: "安装前须知.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; ----- 开始菜单 -----
Name: "{group}\{#MyAppName}"; Filename: "{app}\runtime\python\pythonw.exe"; \
  Parameters: """{app}\main.py"""; WorkingDir: "{app}"; \
  IconFilename: "{app}\static\app.ico"; Tasks: startmenu
Name: "{group}\使用说明"; Filename: "{app}\部署与授权指南.md"; Tasks: startmenu
Name: "{group}\更新日志"; Filename: "{app}\更新日志.md"; Tasks: startmenu
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"; Tasks: startmenu

; ----- 桌面快捷方式 -----
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\runtime\python\pythonw.exe"; \
  Parameters: """{app}\main.py"""; WorkingDir: "{app}"; \
  IconFilename: "{app}\static\app.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加任务:"
Name: "startmenu"; Description: "创建开始菜单快捷方式(&S)"; GroupDescription: "附加任务:"

[Run]
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\main.py"""; \
  WorkingDir: "{app}"; Description: "立即启动 {#MyAppName}(&L)"; \
  Flags: nowait postinstall skipifsilent

[UninstallDelete]
; initial_data 只是随包数据的副本，卸载时整体删除（程序目录中的个人数据仍保留）
Type: filesandordirs; Name: "{app}\initial_data"
; 业务数据目录只在为空时清理；非空目录保留，避免误删个人数据
Type: dirifempty; Name: "{app}\daily_report"
Type: dirifempty; Name: "{app}\recognized"
Type: dirifempty; Name: "{app}\backup"
Type: dirifempty; Name: "{app}\uploads"
Type: dirifempty; Name: "{app}\sheet_cache"
Type: dirifempty; Name: "{app}\待归档"
Type: dirifempty; Name: "{app}\tools\wecom-home"
Type: dirifempty; Name: "{app}\tools\wecom"
Type: dirifempty; Name: "{app}\tools"
Type: dirifempty; Name: "{app}\static"
Type: dirifempty; Name: "{app}\runtime\python"
Type: dirifempty; Name: "{app}\runtime\node"
Type: dirifempty; Name: "{app}\runtime"
Type: dirifempty; Name: "{app}"

[Code]
// ============================================================================
// 安装与卸载逻辑
// ============================================================================

var
  BackupData: Boolean;

// 仅当目标机还没有账号库、也没有待导入种子时才安装种子文件。
function NeedAccountsSeed: Boolean;
begin
  Result := (not FileExists(ExpandConstant('{app}\court\accounts.json'))) and
            (not FileExists(ExpandConstant('{app}\court\accounts.seed.json')));
end;

// 递归复制目录：目标已存在的文件一律跳过，保证升级安装不覆盖个人数据。
procedure CopyDirMissing(const SourceDir, DestDir: string);
var
  FindRec: TFindRec;
  SrcPath, DestPath: string;
begin
  if not ForceDirectories(DestDir) then
    Exit;
  if FindFirst(AddBackslash(SourceDir) + '*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        begin
          SrcPath := AddBackslash(SourceDir) + FindRec.Name;
          DestPath := AddBackslash(DestDir) + FindRec.Name;
          if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
            CopyDirMissing(SrcPath, DestPath)
          else if not FileExists(DestPath) then
            FileCopy(SrcPath, DestPath, False);
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

// 安装完成：把随包的初始业务数据复制进程序目录（已存在的文件保持不动）。
procedure CopyInitialData(const AppDir: string);
var
  InitialDir: string;
begin
  InitialDir := AppDir + '\initial_data';
  if DirExists(InitialDir) then
  begin
    CopyDirMissing(InitialDir, AppDir);
    Log('初始业务数据已按需复制到程序目录');
  end;
end;

// 判断目录是否可写：程序运行期需要在安装目录写入配置与状态文件。
function DirWritable(const Dir: string): Boolean;
var
  ProbePath: string;
begin
  Result := False;
  if not ForceDirectories(Dir) then
    Exit;
  ProbePath := AddBackslash(Dir) + '.write_probe';
  if SaveStringToFile(ProbePath, 'ok', False) then
  begin
    DeleteFile(ProbePath);
    Result := True;
  end;
end;

// 递归复制目录，用于卸载前把个人数据备份到桌面。
procedure CopyDirRecursive(const SourceDir, DestDir: string);
var
  FindRec: TFindRec;
  SrcPath, DestPath: string;
begin
  if not DirExists(DestDir) then
    ForceDirectories(DestDir);
  if FindFirst(AddBackslash(SourceDir) + '*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        begin
          SrcPath := AddBackslash(SourceDir) + FindRec.Name;
          DestPath := AddBackslash(DestDir) + FindRec.Name;
          if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
            CopyDirRecursive(SrcPath, DestPath)
          else
            FileCopy(SrcPath, DestPath, False);
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

// 复制单个个人数据文件或目录到备份目录（不存在则跳过），返回是否备份成功。
function BackupItem(const ItemName, BackupDir: string): Boolean;
var
  SrcPath, DestPath: string;
begin
  Result := True;
  SrcPath := ExpandConstant('{app}\') + ItemName;
  if not FileExists(SrcPath) and not DirExists(SrcPath) then
    Exit;  // 没有这份数据，无需备份
  if not ForceDirectories(BackupDir) then
  begin
    Log('备份目录创建失败: ' + BackupDir);
    Result := False;
    Exit;
  end;
  DestPath := AddBackslash(BackupDir) + ItemName;
  if FileExists(SrcPath) then
    Result := FileCopy(SrcPath, DestPath, False)
  else
  begin
    CopyDirRecursive(SrcPath, DestPath);
    Result := DirExists(DestPath);
  end;
  if not Result then
    Log('备份失败: ' + SrcPath);
end;

// 安装前检查：安装目录必须可写，否则程序启动后无法保存配置。
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not DirWritable(ExpandConstant('{app}')) then
    Result := '所选安装目录不可写：' + ExpandConstant('{app}') + #13#10 +
      '请返回上一步，选择本地可写目录（例如 D:\工作台）后重试。';
end;

// 安装完成：配置模板生成个人配置（已存在则不覆盖，保证升级保留原配置）。
procedure CurStepChanged(CurStep: TSetupStep);
var
  AppDir: string;
begin
  if CurStep = ssPostInstall then
  begin
    AppDir := ExpandConstant('{app}');
    if (not FileExists(AppDir + '\config.json')) and
       FileExists(AppDir + '\config.default.json') then
    begin
      if FileCopy(AppDir + '\config.default.json', AppDir + '\config.json', False) then
        Log('已生成默认配置文件 config.json')
      else
        Log('默认配置文件生成失败，首次启动时将自动创建');
    end;
    // 随包的初始业务数据（别名库/待办/队列/账号种子），只补缺失文件
    CopyInitialData(AppDir);
  end;
end;

// 卸载前确认：默认保留个人数据，并可选择备份到桌面。
function InitializeUninstall(): Boolean;
begin
  Result := False;
  BackupData := False;

  if UninstallSilent then
  begin
    Result := True;
    Exit;
  end;

  if MsgBox('确定要卸载 {#MyAppName} V{#MyAppVersion} 吗？'#13#10#13#10 +
      '卸载只删除程序文件，个人数据（配置、进度、别名库、日报、识别台账）默认保留。',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;

  BackupData := MsgBox('是否在卸载前将个人数据备份到桌面？'#13#10#13#10 +
      '建议备份，便于重新安装后恢复配置与别名库。',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON1) = IDYES;

  Result := True;
end;

// 卸载完成后按需备份个人数据到桌面。
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  BackupDir, FailedItems: string;
begin
  if (CurUninstallStep = usPostUninstall) and BackupData then
  begin
    BackupDir := ExpandConstant('{userdesktop}\工作台_数据备份_' +
      GetDateTimeString('yyyymmdd_hhnnss', '', ''));
    Log('开始备份个人数据到: ' + BackupDir);
    FailedItems := '';
    if not BackupItem('config.json', BackupDir) then FailedItems := FailedItems + 'config.json' + #13#10;
    if not BackupItem('state.json', BackupDir) then FailedItems := FailedItems + 'state.json' + #13#10;
    if not BackupItem('aliases.json', BackupDir) then FailedItems := FailedItems + 'aliases.json' + #13#10;
    if not BackupItem('writes.log', BackupDir) then FailedItems := FailedItems + 'writes.log' + #13#10;
    if not BackupItem('writes.log.1', BackupDir) then FailedItems := FailedItems + 'writes.log.1' + #13#10;
    if not BackupItem('daily_report', BackupDir) then FailedItems := FailedItems + 'daily_report' + #13#10;
    if not BackupItem('recognized', BackupDir) then FailedItems := FailedItems + 'recognized' + #13#10;
    if not BackupItem('backup', BackupDir) then FailedItems := FailedItems + 'backup' + #13#10;
    // 立案账号库（账号/密码为 DPAPI 密文）、本地表格快照与待上传队列、待归档材料
    if not BackupItem('court', BackupDir) then FailedItems := FailedItems + 'court' + #13#10;
    if not BackupItem('sheet_cache', BackupDir) then FailedItems := FailedItems + 'sheet_cache' + #13#10;
    if not BackupItem('uploads', BackupDir) then FailedItems := FailedItems + 'uploads' + #13#10;
    if not BackupItem('待归档', BackupDir) then FailedItems := FailedItems + '待归档' + #13#10;
    if not BackupItem('tools\wecom-home', BackupDir) then FailedItems := FailedItems + 'tools\wecom-home' + #13#10;
    if FailedItems = '' then
      MsgBox('个人数据已备份到：'#13#10 + BackupDir, mbInformation, MB_OK)
    else
    begin
      FailedItems := FailedItems + '备份目录：'#13#10 + BackupDir;
      MsgBox('以下个人数据备份失败，请手动复制后再卸载：'#13#10#13#10 + FailedItems,
        mbError, MB_OK);
    end;
  end;
end;

