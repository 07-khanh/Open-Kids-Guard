; OpenGuard Kids Agent — Windows Graphical Installer (Inno Setup 6)
; Reuses hardened packaging\install-windows.ps1 (NTFS ACLs, self-check,
; lock-safe versioned upgrades, rollback, and DNS/DoH-safe uninstall).
; Zero manual Python, venv, CMD, or file extraction required for parents.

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
AppId={{6B5B1E2A-4D89-4F90-9A1D-8E51B7F3C201}
AppName=OpenGuard Kids Agent
AppVersion={#MyAppVersion}
AppVerName=OpenGuard Kids Agent {#MyAppVersion}
AppPublisher=OpenGuard Kids
AppSupportURL=https://localhost:8008/kids/
DefaultDirName={autopf64}\OGK-Agent
DefaultGroupName=OpenGuard Kids
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=admin
ArchitecturesAllowed={#MyArchAllowed}
ArchitecturesInstallIn64BitMode={#MyArchAllowed}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=OGK-Agent-Setup-{#MyArchTag}
UninstallDisplayName=OpenGuard Kids Agent (Bảo vệ máy con)
UninstallDisplayIcon={app}\OGK-Agent.exe
CloseApplications=no
RestartApplications=no
ChangesEnvironment=no

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupWindowTitle=Cài đặt %1
UninstallAppTitle=Gỡ cài đặt
UninstallAppFullTitle=Gỡ cài đặt %1
WelcomeLabel1=Chào mừng bạn đến với Trình cài đặt [name]
WelcomeLabel2=Chương trình sẽ cài đặt [name/ver] vào máy tính của con tại thư mục được bảo vệ (Program Files) với quyền bảo mật Windows chuẩn.%n%nNếu máy đã cài phiên bản cũ, trình cài đặt sẽ tự động nâng cấp an toàn mà không làm mất dữ liệu ghép đôi hay chính sách gia đình.
ClickNext=Nhấn Tiếp tục để cài đặt, hoặc Hủy để thoát.
ClickFinish=Nhấn Hoàn tất để thoát trình cài đặt.
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Trình cài đặt đã sẵn sàng cài đặt [name] lên máy tính này.
ReadyLabel2a=Nhấn Cài đặt để sao chép tập tin, thiết lập quyền bảo vệ thư mục và kiểm tra tính toàn vẹn gói cài đặt.
ReadyLabel2b=Nhấn Cài đặt để bắt đầu cài đặt vào thư mục bảo vệ C:\Program Files\OGK-Agent.
WizardInstalling=Đang cài đặt
InstallingLabel=Đang cài đặt và kiểm tra an toàn [name], vui lòng chờ trong giây lát...
StatusExtractingFiles=Đang giải nén các tệp chương trình...
StatusCreateIcons=Đang tạo lối tắt trong Start Menu...
StatusUninstalling=Đang gỡ cài đặt %1...
FinishedHeadingLabel=Hoàn tất cài đặt [name]
FinishedLabelNoIcons=Đã cài đặt [name] thành công vào thư mục bảo vệ.%n%nNhấn Hoàn tất để mở Trợ lý Thiết lập & Ghép đôi máy con với Máy chủ Gia đình.
FinishedLabel=Đã cài đặt [name] thành công vào thư mục bảo vệ.%n%nNhấn Hoàn tất để mở Trợ lý Thiết lập & Ghép đôi máy con với Máy chủ Gia đình.
ButtonNext=&Tiếp tục >
ButtonBack=< &Quay lại
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ButtonCancel=&Hủy
ConfirmUninstall=Bạn có chắc chắn muốn gỡ cài đặt %1 khỏi máy tính này?%n%nHệ thống sẽ khôi phục DNS trình duyệt và mạng Windows về trạng thái ban đầu trước khi xóa tệp chương trình.
UninstalledAll=Đã gỡ cài đặt %1 thành công khỏi máy tính.

[CustomMessages]
InstallingHardened=Đang áp dụng quyền bảo mật NTFS, kiểm tra chữ ký gói và cập nhật dịch vụ an toàn...
LaunchSetupWizard=Mở Trợ lý Thiết lập && Ghép đôi máy con ngay bây giờ
ShortcutSetup=Thiết lập & Ghép đôi máy con
ShortcutMaintenance=Kiểm tra, Sửa chữa & Gỡ cài đặt
ShortcutExtension=Hướng dẫn Cài đặt Tiện ích Trình duyệt
ShortcutUninstall=Gỡ cài đặt OpenGuard Kids Agent
HardenedInstallFailed=Cài đặt hoặc nâng cấp an toàn không thành công (mã lỗi %1).%n%nDịch vụ bảo vệ không bị khởi chạy với gói chưa được kiểm tra. Vui lòng xem thông báo hoặc chạy lại trình cài đặt với quyền Quản trị viên.
AskRemoveData=Bạn có muốn XÓA LUÔN dữ liệu cấu hình và khóa ghép đôi trong thư mục ProgramData\OGK-Agent không?%n%n• Chọn KHÔNG (khuyên dùng) nếu bạn sắp cài lại hoặc sửa lỗi.%n• Chọn CÓ nếu bạn muốn gỡ sạch hoàn toàn máy con này (chỉ thực hiện sau khi DNS khôi phục thành công).
DnsRestoreWarning=Cảnh báo: Khôi phục DNS/DoH Windows chưa hoàn tất (mã lỗi 2).%n%nNhật ký khôi phục (dns-settings-journal.json) và thư mục ProgramData\OGK-Agent ĐÃ ĐƯỢC GIỮ LẠI an toàn để tránh mất mạng.%n%nVui lòng mở mục Cài đặt Mạng Windows hoặc công cụ Sửa chữa để khôi phục DNS về Tự động (DHCP).

[Files]
; Stage the frozen bundle into {tmp} so locked files under {app} (e.g. servicemanager.pyd)
; are handled safely by install-windows.ps1 without partial overwrites or killing OS services.
Source: "..\dist\OGK-Agent\*"; DestDir: "{tmp}\ogk-agent-stage\OGK-Agent"; Flags: ignoreversion recursesubdirs createallsubdirs deleteafterinstall
Source: "install-windows.ps1"; DestDir: "{tmp}\ogk-agent-stage"; Flags: ignoreversion deleteafterinstall
Source: "CaiDat_MayCon.bat"; DestDir: "{tmp}\ogk-agent-stage"; Flags: ignoreversion deleteafterinstall
; Keep management scripts alongside the installation for Repair & Clean Uninstall.
Source: "install-windows.ps1"; DestDir: "{app}\scripts"; Flags: ignoreversion
Source: "CaiDat_MayCon.bat"; DestDir: "{app}\scripts"; Flags: ignoreversion

[Icons]
Name: "{group}\{cm:ShortcutSetup}"; Filename: "{app}\OGK-Agent.exe"; Parameters: "setup"; WorkingDir: "{app}"
Name: "{group}\{cm:ShortcutMaintenance}"; Filename: "{app}\OGK-Agent.exe"; Parameters: "maintenance"; WorkingDir: "{app}"
Name: "{group}\{cm:ShortcutExtension}"; Filename: "{app}\OGK-Agent.exe"; Parameters: "extension-guide"; WorkingDir: "{app}"
Name: "{group}\{cm:ShortcutUninstall}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\OGK-Agent.exe"; Parameters: "setup"; WorkingDir: "{app}"; Description: "{cm:LaunchSetupWizard}"; Flags: postinstall nowait skipifsilent; Check: ShouldLaunchSetupWizard

[Code]
var
  HardenedInstallSucceeded: Boolean;
  IsFreshInstall: Boolean;
  RemoveUserDataOnUninstall: Boolean;

function InitializeSetup(): Boolean;
begin
  HardenedInstallSucceeded := False;
  IsFreshInstall := not FileExists(ExpandConstant('{commonappdata}\OGK-Agent\service.json'));
  Result := True;
end;

function ShouldLaunchSetupWizard(): Boolean;
begin
  Result := HardenedInstallSucceeded and IsFreshInstall;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Params: String;
  PsExe: String;
begin
  if CurStep = ssPostInstall then
  begin
    PsExe := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    Params := '-NoProfile -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{tmp}\ogk-agent-stage\install-windows.ps1') +
      '" -Mode Auto -Source "' +
      ExpandConstant('{tmp}\ogk-agent-stage\OGK-Agent') +
      '" -InstallRoot "' +
      ExpandConstant('{app}') +
      '" -UseVersionedRelease -SkipWizard';
    WizardForm.StatusLabel.Caption := ExpandConstant('{cm:InstallingHardened}');
    if not Exec(PsExe, Params, ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
    begin
      HardenedInstallSucceeded := False;
      MsgBox(FmtMessage(ExpandConstant('{cm:HardenedInstallFailed}'), [IntToStr(ResultCode)]), mbCriticalError, MB_OK);
      Abort;
    end
    else
    begin
      HardenedInstallSucceeded := True;
    end;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  RemoveUserDataOnUninstall := False;
  if not UninstallSilent then
  begin
    if MsgBox(ExpandConstant('{cm:AskRemoveData}'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      RemoveUserDataOnUninstall := True;
  end;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  PsExe: String;
  ScriptPath: String;
  Params: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    PsExe := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    ScriptPath := ExpandConstant('{app}\scripts\install-windows.ps1');
    if FileExists(ScriptPath) then
    begin
      Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ScriptPath +
        '" -Mode Uninstall -KeepInstallDir -InstallRoot "' + ExpandConstant('{app}') + '"';
      if RemoveUserDataOnUninstall then
        Params := Params + ' -RemoveData';
      if Exec(PsExe, Params, ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
      begin
        if ResultCode = 2 then
        begin
          MsgBox(ExpandConstant('{cm:DnsRestoreWarning}'), mbError, MB_OK);
        end;
      end;
    end;
  end;
end;
