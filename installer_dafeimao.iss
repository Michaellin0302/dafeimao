; 大肥猫 Windows 安装程序（Inno Setup 6）
;
; 用法：
;   1. 先跑 pyinstaller --clean --noconfirm build_dafeimao.spec 生成 dist\大肥猫\
;   2. 双击本文件（或用 ISCC.exe 编译）→ 输出 installer\大肥猫-Setup-<版本>.exe
;
; 设计要点：
;   - 按用户安装（PrivilegesRequired=lowest），不需要管理员权限，
;     装到 %LOCALAPPDATA%\Programs\ 下，卸载时也只清自己那部分。
;   - 数据在 %APPDATA%\DaFeiMao\，**卸载时默认保留**，重装/升级不会丢便笺待办。
;   - 开机自启是可选任务，默认不勾 —— 不替用户做决定。

#define AppName "大肥猫"
#define AppVersion "2.1.0"
#define AppPublisher "大肥猫"
#define AppExe "大肥猫.exe"
#define BuildDir "dist\大肥猫"

[Setup]
AppId={{8D3F1A62-64B7-4C0E-9A21-7E5C3B9D4F18}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=大肥猫-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
; 关掉"启动大肥猫"这个勾选框的默认值，避免装完就弹窗
DisableFinishedPage=no

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "开机时自动启动大肥猫"; GroupDescription: "可选："; Flags: unchecked
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "可选："; Flags: checkedonce

[Files]
; 整个 onedir 产物，不做任何筛选
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; 开机自启：只写 HKCU，卸载时自动清掉
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "DaFeiMao"; \
    ValueData: """{app}\{#AppExe}"""; \
    Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "现在启动大肥猫"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 只清程序目录里运行时可能产生的东西；不碰 %APPDATA%\DaFeiMao
Type: filesandordirs; Name: "{app}\_internal"

[Code]
// 卸载时问一句要不要连数据一起删。默认「否」——便笺和待办是用户的东西，
// 不该因为卸载程序就被悄悄抹掉。
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Answer: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\DaFeiMao');
    if DirExists(DataDir) then
    begin
      Answer := MsgBox('要一起删除你的便笺和待办吗？' + #13#10 + #13#10 +
                       '位置：' + DataDir + #13#10 +
                       '选「否」会保留，以后重装还能接着用。',
                       mbConfirmation, MB_YESNO or MB_DEFBUTTON2);
      if Answer = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
