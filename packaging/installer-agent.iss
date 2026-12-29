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
WizardImageFile=assets\installer-agent-wizard.bmp
WizardSmallImageFile=assets\installer-agent-small.bmp
WizardImageStretch=no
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
WelcomeLabel1=Cài đặt OpenGuard Kids Agent
WelcomeLabel2=Cài đặt ứng dụng bảo vệ [name/ver] lên máy tính Windows của con.%n%n• Sao chép tệp vào thư mục được bảo vệ C:\Program Files\OGK-Agent với quyền bảo mật Windows chuẩn.%n• Sau khi cài đặt tệp xong, Trợ lý Thiết lập sẽ mở để bạn kết nối Máy chủ Gia đình, đối chiếu chứng chỉ HTTPS và ghép đôi thiết bị.%n• Lưu ý: Việc bảo vệ chỉ bắt đầu sau khi bạn hoàn tất ghép đôi và áp dụng quy tắc bảo vệ đầu tiên.
ClickNext=Nhấn Tiếp tục để xem lại và cài đặt.
ClickFinish=Nhấn Hoàn tất để chuyển sang bước tiếp theo.
WizardPreparing=Đang chuẩn bị cài đặt
PreparingDesc=Đang kiểm tra các tệp cần cài đặt cho [name]…
WizardReady=Sẵn sàng cài đặt
ReadyLabel1=Chương trình sẽ cài đặt OpenGuard Kids Agent vào C:\Program Files\OGK-Agent, áp dụng quyền bảo mật thư mục và kiểm tra tính toàn vẹn gói cài đặt.
ReadyLabel2a=Nhấn Cài đặt để bắt đầu.
ReadyLabel2b=Nhấn Cài đặt để bắt đầu cài đặt vào C:\Program Files\OGK-Agent.
WizardInstalling=Đang cài đặt
InstallingLabel=Đang sao chép tệp và kiểm tra an toàn OpenGuard Kids Agent…
StatusExtractFiles=Đang giải nén các tệp chương trình…
StatusCreateDirs=Đang tạo thư mục cài đặt…
StatusCreateIcons=Đang tạo lối tắt trong Start Menu…
StatusCreateIniEntries=Đang ghi cấu hình khởi chạy…
StatusCreateRegistryEntries=Đang đăng ký ứng dụng với Windows…
StatusSavingUninstall=Đang lưu thông tin gỡ cài đặt…
StatusRunProgram=Đang áp dụng quyền bảo mật và hoàn tất cài đặt…
StatusRollback=Đang hoàn tác thay đổi…
StatusUninstalling=Đang gỡ cài đặt %1…
FinishedHeadingLabel=Đã cài đặt tệp [name]
FinishedLabelNoIcons=Đã cài đặt xong tệp OpenGuard Kids Agent vào thư mục bảo vệ.%n%nTiếp theo: Giữ ô bên dưới được chọn và nhấn Hoàn tất để mở Trợ lý Thiết lập & Ghép đôi máy con (việc bảo vệ sẽ chỉ kích hoạt sau khi ghép đôi thành công).
FinishedLabel=Đã cài đặt xong tệp OpenGuard Kids Agent vào thư mục bảo vệ.%n%nTiếp theo: Giữ ô bên dưới được chọn và nhấn Hoàn tất để mở Trợ lý Thiết lập & Ghép đôi máy con (việc bảo vệ sẽ chỉ kích hoạt sau khi ghép đôi thành công).
ButtonNext=&Tiếp tục >
ButtonBack=< &Quay lại
ButtonInstall=&Cài đặt
ButtonFinish=&Hoàn tất
ButtonCancel=&Hủy
ButtonYes=&Có
ButtonNo=&Không
ButtonOK=Đồng ý
ExitSetupTitle=Thoát trình cài đặt
ExitSetupMessage=Quá trình cài đặt chưa hoàn tất. Nếu thoát bây giờ, OpenGuard Kids Agent sẽ chưa được cài đặt.%n%nBạn có chắc chắn muốn thoát?
ConfirmUninstall=Bạn có chắc chắn muốn gỡ cài đặt %1 khỏi máy tính này?%n%nHệ thống sẽ khôi phục DNS trình duyệt và mạng Windows về trạng thái ban đầu trước khi xóa tệp chương trình.
UninstalledAll=Đã gỡ cài đặt %1 thành công khỏi máy tính.

[CustomMessages]
UpgradeWelcomeTitle=Nâng cấp OpenGuard Kids Agent
UpgradeWelcomeBody=Phát hiện máy tính này đã cài đặt và ghép đôi OpenGuard Kids Agent.%n%n• Trình cài đặt sẽ cập nhật tệp ứng dụng an toàn (tự xử lý tệp đang khóa) và khởi động lại dịch vụ bảo vệ.%n• Khóa ghép đôi, chứng chỉ tin cậy và quy tắc bảo vệ hiện tại trong ProgramData\OGK-Agent sẽ được GIỮ NGUYÊN — không cần ghép đôi lại.%n%nNhấn Tiếp tục để tiến hành nâng cấp.
UpgradeReadyBody=Chương trình sẽ nâng cấp OpenGuard Kids Agent, giữ nguyên trạng thái ghép đôi hiện có và khởi động lại dịch vụ bảo vệ. Nhấn Cài đặt để bắt đầu.
UpgradeFinishTitle=Đã nâng cấp OpenGuard Kids Agent
UpgradeFinishBody=Đã cập nhật OpenGuard Kids Agent và giữ nguyên cấu hình ghép đôi hiện có.%n%nNhấn Hoàn tất để đóng trình cài đặt. Bạn có thể mở "Kiểm tra, Sửa chữa & Gỡ cài đặt" trong Start Menu nếu muốn kiểm tra sức khỏe dịch vụ.
InstallingHardened=Đang áp dụng quyền bảo mật NTFS, kiểm tra toàn vẹn gói và cập nhật dịch vụ an toàn…
LaunchSetupWizard=Mở Trợ lý Thiết lập && Ghép đôi máy con ngay bây giờ
ShortcutSetup=Thiết lập & Ghép đôi máy con
ShortcutMaintenance=Kiểm tra, Sửa chữa & Gỡ cài đặt
ShortcutExtension=Hướng dẫn Cài đặt Tiện ích Trình duyệt
ShortcutUninstall=Gỡ cài đặt OpenGuard Kids Agent
HardenedInstallFailed=Cài đặt hoặc nâng cấp an toàn không thành công (mã lỗi %1).%n%nDịch vụ bảo vệ không bị khởi chạy với gói chưa được kiểm tra. Vui lòng xem thông báo hoặc chạy lại trình cài đặt với quyền Quản trị viên.
AskRemoveData=Bạn có muốn XÓA LUÔN dữ liệu cấu hình và khóa ghép đôi trong thư mục ProgramData\OGK-Agent không?%n%n• Chọn KHÔNG (khuyên dùng) nếu bạn sắp cài lại hoặc sửa lỗi.%n• Chọn CÓ nếu bạn muốn gỡ sạch hoàn toàn máy con này (chỉ thực hiện sau khi DNS khôi phục thành công).
DnsRestoreWarning=Cảnh báo: Khôi phục DNS/DoH Windows chưa hoàn tất (mã lỗi 2).%n%nNhật ký khôi phục (dns-settings-journal.json) và thư mục ProgramData\OGK-Agent ĐÃ ĐƯỢC GIỮ LẠI an toàn để tránh mất mạng.%n%nVui lòng mở mục Cài đặt Mạng Windows hoặc công cụ Sửa chữa để khôi phục DNS về Tự động (DHCP).
UninstallCleanupWarning=Cảnh báo: Bước dừng dịch vụ và khôi phục hệ thống khi gỡ cài đặt trả về mã lỗi %1.%n%nDữ liệu khôi phục trong ProgramData\OGK-Agent được giữ lại để tránh gián đoạn mạng. Vui lòng kiểm tra Dịch vụ Windows và Cài đặt Mạng trước khi xóa thủ công.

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

procedure InitializeWizard();
begin
  if not IsFreshInstall then
  begin
    WizardForm.WelcomeLabel1.Caption := ExpandConstant('{cm:UpgradeWelcomeTitle}');
    WizardForm.WelcomeLabel2.Caption := ExpandConstant('{cm:UpgradeWelcomeBody}');
    WizardForm.ReadyLabel.Caption := ExpandConstant('{cm:UpgradeReadyBody}');
    WizardForm.FinishedHeadingLabel.Caption := ExpandConstant('{cm:UpgradeFinishTitle}');
    WizardForm.FinishedLabel.Caption := ExpandConstant('{cm:UpgradeFinishBody}');
  end;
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
        end
        else if ResultCode <> 0 then
        begin
          MsgBox(FmtMessage(ExpandConstant('{cm:UninstallCleanupWarning}'), [IntToStr(ResultCode)]), mbError, MB_OK);
        end;
      end
      else
      begin
        MsgBox(FmtMessage(ExpandConstant('{cm:UninstallCleanupWarning}'), ['-1']), mbError, MB_OK);
      end;
    end;
  end;
end;
