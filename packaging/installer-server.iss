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
WizardImageFile=assets\installer-server-wizard.bmp
WizardSmallImageFile=assets\installer-server-small.bmp
WizardImageStretch=no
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
WelcomeLabel1=Cài đặt OpenGuard Kids Server
WelcomeLabel2=Cài đặt Máy chủ Gia đình [name/ver] lên máy tính của phụ huynh.%n%n• Tự động đóng gói sẵn toàn bộ môi trường chạy (không cần cài Python hay gõ lệnh).%n• Sau khi sao chép tệp xong, Trợ lý Thiết lập sẽ hướng dẫn tạo tài khoản phụ huynh, kích hoạt HTTPS nội bộ và kết nối máy tính của con.%n• Việc thiết lập máy chủ chỉ hoàn tất sau khi bạn hoàn thành Trợ lý Thiết lập ở bước kế tiếp.
ClickNext=Nhấn Tiếp tục để xem lại và cài đặt.
ClickFinish=Nhấn Hoàn tất để chuyển sang bước tiếp theo.
WizardPreparing=Đang chuẩn bị cài đặt
PreparingDesc=Đang kiểm tra các tệp cần cập nhật cho [name]…
ApplicationsFound=Các tiến trình sau đang sử dụng tệp cần cập nhật. Nên chọn đóng tự động để tiếp tục:
ApplicationsFound2=Các tiến trình sau đang sử dụng tệp cần cập nhật. Nên chọn đóng tự động để tiếp tục:
CloseApplications=&Tự động đóng các ứng dụng đang chạy
DontCloseApplications=&Không đóng ứng dụng
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Chương trình sẽ sao chép tệp OpenGuard Kids Server vào thư mục ứng dụng của bạn và tạo lối tắt trong Start Menu.
ReadyLabel2a=Nhấn Cài đặt để bắt đầu.
ReadyLabel2b=Nhấn Cài đặt để bắt đầu sao chép tệp OpenGuard Kids Server.
WizardInstalling=Đang cài đặt
InstallingLabel=Đang sao chép tệp chương trình OpenGuard Kids Server lên máy tính…
StatusExtractFiles=Đang giải nén các tệp chương trình…
StatusCreateDirs=Đang tạo thư mục cài đặt…
StatusCreateIcons=Đang tạo lối tắt trong Start Menu…
StatusCreateIniEntries=Đang ghi cấu hình khởi chạy…
StatusCreateRegistryEntries=Đang đăng ký ứng dụng với Windows…
StatusSavingUninstall=Đang lưu thông tin gỡ cài đặt…
StatusRunProgram=Đang hoàn tất bước cài đặt…
StatusRollback=Đang hoàn tác thay đổi…
StatusUninstalling=Đang gỡ cài đặt %1…
FinishedHeadingLabel=Đã cài đặt tệp [name]
FinishedLabelNoIcons=Đã sao chép xong tệp OpenGuard Kids Server.%n%nTiếp theo: Giữ ô bên dưới được chọn và nhấn Hoàn tất để mở Trợ lý Thiết lập Máy chủ Gia đình.
FinishedLabel=Đã sao chép xong tệp OpenGuard Kids Server.%n%nTiếp theo: Giữ ô bên dưới được chọn và nhấn Hoàn tất để mở Trợ lý Thiết lập Máy chủ Gia đình.
ButtonNext=&Tiếp tục >
ButtonBack=< &Quay lại
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ButtonCancel=&Hủy
ButtonYes=&Có
ButtonNo=&Không
ButtonOK=Đồng ý
ExitSetupTitle=Thoát trình cài đặt
ExitSetupMessage=Quá trình cài đặt chưa hoàn tất. Nếu thoát bây giờ, OpenGuard Kids Server sẽ chưa được cài đặt.%n%nBạn có chắc chắn muốn thoát?
ConfirmUninstall=Bạn có chắc chắn muốn gỡ cài đặt %1 khỏi máy tính này?%n%nDữ liệu gia đình (tài khoản, quy tắc, chứng chỉ HTTPS) sẽ được hỏi riêng trước khi xóa.
UninstalledAll=Đã gỡ cài đặt %1 thành công khỏi máy tính.

[CustomMessages]
UpgradeWelcomeTitle=Nâng cấp OpenGuard Kids Server
UpgradeWelcomeBody=Phát hiện OpenGuard Kids Server đã được cài đặt trên máy tính này.%n%n• Quá trình nâng cấp sẽ cập nhật tệp chương trình lên phiên bản mới nhất.%n• Tài khoản phụ huynh, hồ sơ trẻ, thiết bị đã ghép đôi, quy tắc bảo vệ và chứng chỉ HTTPS hiện tại sẽ được GIỮ NGUYÊN an toàn.%n%nNhấn Tiếp tục để tiến hành nâng cấp.
UpgradeReadyBody=Chương trình sẽ nâng cấp OpenGuard Kids Server và giữ nguyên toàn bộ dữ liệu gia đình hiện có. Nhấn Cài đặt để bắt đầu.
UpgradeFinishTitle=Đã nâng cấp OpenGuard Kids Server
UpgradeFinishBody=Đã cập nhật tệp OpenGuard Kids Server thành công và giữ nguyên dữ liệu gia đình của bạn.%n%nNhấn Hoàn tất để khởi chạy lại Máy chủ Gia đình trong Khay hệ thống.
LaunchServerApp=Mở Trợ lý Thiết lập && Khởi chạy OpenGuard Kids Server ngay bây giờ
LaunchServerUpgrade=Khởi chạy lại OpenGuard Kids Server ngay bây giờ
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
Filename: "{app}\OGK-Server.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchServerApp}"; Flags: postinstall nowait skipifsilent; Check: IsFreshServerInstall
Filename: "{app}\OGK-Server.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchServerUpgrade}"; Flags: postinstall nowait skipifsilent; Check: IsUpgradeServerInstall

[Code]
var
  RemoveServerDataOnUninstall: Boolean;
  HasExistingServerState: Boolean;

function InitializeSetup(): Boolean;
begin
  HasExistingServerState := FileExists(ExpandConstant('{localappdata}\OGK-Server\ogk.db'))
    or FileExists(ExpandConstant('{localappdata}\Programs\OGK-Server\OGK-Server.exe'));
  Result := True;
end;

function IsFreshServerInstall(): Boolean;
begin
  Result := not HasExistingServerState;
end;

function IsUpgradeServerInstall(): Boolean;
begin
  Result := HasExistingServerState;
end;

procedure InitializeWizard();
begin
  if HasExistingServerState then
  begin
    WizardForm.WelcomeLabel1.Caption := ExpandConstant('{cm:UpgradeWelcomeTitle}');
    WizardForm.WelcomeLabel2.Caption := ExpandConstant('{cm:UpgradeWelcomeBody}');
    WizardForm.ReadyLabel1.Caption := ExpandConstant('{cm:UpgradeReadyBody}');
    WizardForm.FinishedHeadingLabel.Caption := ExpandConstant('{cm:UpgradeFinishTitle}');
    WizardForm.FinishedLabel.Caption := ExpandConstant('{cm:UpgradeFinishBody}');
  end;
end;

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
