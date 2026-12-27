; OpenGuard Kids Server — Windows Graphical Installer (Inno Setup 6)
; Standalone parent-PC installer: bundles Python runtime, FastAPI backend,
; offline web UI, browser-extension/, and Server Setup Wizard + System Tray.
; No manual Python, virtual environment, or terminal commands required.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef MyArchTag
  #define MyArchTag "x64"
#endif
#ifndef MyArchAllowed
  #define MyArchAllowed "x64compatible"
#endif

[Setup]
AppId={{4A2E7C18-9F31-4B6D-8C24-7D91A6E5B302}
AppName=OpenGuard Kids Server
AppVersion={#MyAppVersion}
AppVerName=OpenGuard Kids Server {#MyAppVersion}
AppPublisher=OpenGuard Kids
DefaultDirName={localappdata}\Programs\OGK-Server
DefaultGroupName=OpenGuard Kids
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed={#MyArchAllowed}
ArchitecturesInstallIn64BitMode={#MyArchAllowed}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=OGK-Server-Setup-{#MyArchTag}
UninstallDisplayName=OpenGuard Kids Server (Máy chủ Gia đình)
UninstallDisplayIcon={app}\OGK-Server.exe
CloseApplications=yes
CloseApplicationsFilter=*.exe
RestartApplications=no

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupWindowTitle=Cài đặt %1
UninstallAppTitle=Gỡ cài đặt
UninstallAppFullTitle=Gỡ cài đặt %1
WelcomeLabel1=Chào mừng bạn đến với Trình cài đặt [name]
WelcomeLabel2=Chương trình sẽ cài đặt [name/ver] lên máy tính của phụ huynh.%n%nBạn KHÔNG cần cài đặt Python hay chạy dòng lệnh. Nếu máy đã có dữ liệu gia đình từ phiên bản trước, trình cài đặt sẽ tự động giữ nguyên tài khoản, chứng chỉ HTTPS và các thiết bị đã ghép đôi.
ClickNext=Nhấn Tiếp tục để cài đặt, hoặc Hủy để thoát.
ClickFinish=Nhấn Hoàn tất để thoát trình cài đặt.
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Trình cài đặt đã sẵn sàng cài đặt [name] lên máy tính này.
ReadyLabel2a=Nhấn Cài đặt để sao chép chương trình và tạo lối tắt trong Start Menu.
ReadyLabel2b=Nhấn Cài đặt để bắt đầu cài đặt OpenGuard Kids Server lên máy tính này.
WizardInstalling=Đang cài đặt
InstallingLabel=Đang cài đặt [name], vui lòng chờ trong giây lát...
StatusExtractingFiles=Đang giải nén các tệp chương trình...
StatusCreateIcons=Đang tạo lối tắt trong Start Menu...
StatusUninstalling=Đang gỡ cài đặt %1...
FinishedHeadingLabel=Hoàn tất cài đặt [name]
FinishedLabelNoIcons=Đã cài đặt [name] thành công.%n%nNhấn Hoàn tất để mở Trợ lý Thiết lập Máy chủ Gia đình và Khay hệ thống (System Tray).
FinishedLabel=Đã cài đặt [name] thành công.%n%nNhấn Hoàn tất để mở Trợ lý Thiết lập Máy chủ Gia đình và Khay hệ thống (System Tray).
ButtonNext=&Tiếp tục >
ButtonBack=< &Quay lại
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ButtonCancel=&Hủy
ConfirmUninstall=Bạn có chắc chắn muốn gỡ cài đặt %1 khỏi máy tính này?%n%nDữ liệu gia đình (tài khoản, chính sách, chứng chỉ HTTPS) sẽ được hỏi riêng trước khi xóa.
UninstalledAll=Đã gỡ cài đặt %1 thành công khỏi máy tính.

[CustomMessages]
LaunchServerApp=Mở Trợ lý Thiết lập && Khởi chạy OpenGuard Kids Server ngay bây giờ
ShortcutServer=OpenGuard Kids Server
ShortcutWizard=Thiết lập lại Máy chủ Gia đình
ShortcutUninstall=Gỡ cài đặt OpenGuard Kids Server
AskRemoveServerData=Bạn có muốn XÓA LUÔN dữ liệu Máy chủ Gia đình (%1) bao gồm tài khoản phụ huynh, hồ sơ con, chứng chỉ HTTPS và nhật ký không?%n%n• Chọn KHÔNG (khuyên dùng) để giữ lại dữ liệu cho lần cài đặt lại sau.%n• Chọn CÓ để xóa sạch hoàn toàn dữ liệu máy chủ.

[Files]
Source: "..\dist\OGK-Server\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OpenGuard Kids\{cm:ShortcutServer}"; Filename: "{app}\OGK-Server.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\OpenGuard Kids\{cm:ShortcutWizard}"; Filename: "{app}\OGK-Server.exe"; Parameters: "--wizard"; WorkingDir: "{app}"
Name: "{autoprograms}\OpenGuard Kids\{cm:ShortcutUninstall}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\OGK-Server.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchServerApp}"; Flags: postinstall nowait skipifsilent

[Code]
var
  RemoveServerDataOnUninstall: Boolean;

function InitializeUninstall(): Boolean;
var
  DataDir: String;
begin
  RemoveServerDataOnUninstall := False;
  DataDir := ExpandConstant('{localappdata}\OGK-Server');
  if (not UninstallSilent) and DirExists(DataDir) then
  begin
    if MsgBox(FmtMessage(ExpandConstant('{cm:AskRemoveServerData}'), [DataDir]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      RemoveServerDataOnUninstall := True;
  end;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // Remove per-user autostart entry cleanly if registered by the Server Tray.
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'OpenGuardKidsServer');
    DataDir := ExpandConstant('{localappdata}\OGK-Server');
    if RemoveServerDataOnUninstall and DirExists(DataDir) then
    begin
      DelTree(DataDir, True, True, True);
    end;
  end;
end;
