# Nghiệm thu phát hành Windows 10/11 x64 và trình diễn hai thiết bị

Trạng thái: **chưa thực thi đầy đủ trên Windows 10/11 `AMD64` gốc (`F-P0-05` OPEN)**. Chạy trên cả
Windows 10 x64 và Windows 11 x64, sử dụng Python 3.13 và các phiên bản Chrome/Edge hiện hành đã
khai báo. Ghi lại số build hệ điều hành thực tế, phiên bản trình duyệt, mã SHA-256 của gói phân
phối, ngày kiểm thử, người kiểm thử, kết quả quan sát/kỳ vọng, số đo thời gian trôi qua và đường
dẫn bằng chứng cục bộ cho từng ô kiểm tra. Một mục không có bằng chứng được coi là đang chờ xử lý,
không phải đạt. Không sử dụng dữ liệu trẻ em thật.

Điều kiện tiên quyết: [cấp phát tin cậy](./auth-and-trust.md),
[vận hành dịch vụ](../agent/SERVICE.md), [đo thời gian ngoại tuyến](./offline-and-timing.md),
[vận hành bảng điều khiển/báo cáo](./v1-dashboards-and-reports.md),
[triển khai DNS](../agent/DNS.md), [vòng đời/sử dụng hợp pháp](./lifecycle-and-release.md).
Sử dụng một máy chủ HTTPS trên mạng LAN tin cậy, hai thiết bị Windows đăng ký riêng biệt cho một
hồ sơ trẻ em tổng hợp, một hồ sơ anh/chị/em riêng biệt và một tài khoản trẻ em không phải quản trị
viên trên mỗi thiết bị. Luôn có sẵn quản trị viên đồng thuận cùng điện thoại khẩn cấp hoặc thiết bị
khẩn cấp riêng không bị giới hạn. Không dùng trạm chuyển tiếp công cộng hay telemetry.

> **Trình thu thập bằng chứng Windows tự động:** Sau khi biên dịch/cài đặt trên Windows 10/11 x64,
> chạy bộ kiểm thử không phá hủy
> [packaging/run-windows-acceptance.ps1](../packaging/run-windows-acceptance.ps1)
> (`powershell -ExecutionPolicy Bypass -File packaging/run-windows-acceptance.ps1 -Stage All`,
> hoặc từng giai đoạn `Preflight`, `Service`, `DNS`, `Retention`, `Tests`) để thu thập
> kiểm kê OS/trình duyệt/SHA-256, kiểm tra PowerShell AST, `self-check`
> (`dns_udp_connreset_disabled`, `dns_in_place_reload`, `command_skew_guard`),
> cô lập SCM/ACL/`LocalSystem` DPAPI, kiểm tra trực tiếp 3 tập mẫu DNS + SafeSearch + NT6
> kèm đối chiếu nhật ký chẩn đoán, lưu giữ 90 ngày trên CSDL dùng một lần cô lập và nhật ký
> pytest/Node trên Windows gốc vào `%TEMP%\ogk-acceptance-evidence-<timestamp>\summary.md`.
> Bộ kiểm thử này không bao giờ đặt lại hay làm thay đổi bất kỳ cơ sở dữ liệu thực nào.

## Biên dịch và cài đặt (quyết định 5; mốc 6/7/14)

1. Trên máy Windows x64 sạch cài CPython 3.13 (bao gồm Tk), tạo `.venv` bằng
   `py -3.13 -m venv .venv`, rồi chạy
   `powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1`.
   Kiểm tra kỹ tập lệnh trước khi chấp nhận ngoại lệ execution-policy. Tập lệnh cài đặt các bộ gói
   thực thi/biên dịch đã khóa phiên bản, chạy pip check và tạo gói đóng gói dạng thư mục (onedir).
   Gói phụ thuộc lúc biên dịch tách biệt với gói thực thi sản xuất; `requirements/compile.py` biên
   dịch lại toàn bộ bốn bộ tệp đầu vào/khóa bằng pip-tools.
2. Kiểm tra `dist/OGK-Agent/OGK-Agent.exe` và toàn bộ thư mục `_internal`, tập dữ liệu DNS/PSL,
   tzdata, runtime Tk, cryptography và các DLL của pywin32 đều có mặt. Kiểm tra các cảnh báo của
   PyInstaller và kích hoạt thử các hidden import trước khi chấp nhận bản dựng. Ghi lại các mã băm
   từ `dist/windows-bundle-sha256.csv`. Có thể tùy chọn ký số bằng chứng chỉ Authenticode quản lý
   riêng của phòng lab; ghi lại kết quả xác minh chữ ký. Không có thông tin xác thực, khóa bí mật,
   tệp bootstrap, cơ sở dữ liệu, trình kiểm tra nội dung hay mô hình AI nào được nằm trong gói phân
   phối.
3. Sao chép **toàn bộ thư mục** vào `C:\Program Files\OGK-Agent` bằng tài khoản quản trị viên. Áp
   dụng quyền đọc/thực thi kế thừa cho Users và toàn quyền chỉ cho SYSTEM/Administrators; trẻ em
   không được có quyền ghi vào tệp thực thi, DLL hay thư mục cha. Kiểm tra đầu ra `icacls`. Giữ
   chẩn đoán console; không đưa vào cơ chế chạy ẩn lén lút. Tệp thực thi dịch vụ không phải là giao
   diện tương tác.
4. Sao chép chứng chỉ máy chủ đã được phụ huynh xác minh (`cert.pem`) và gói tin cậy công khai
   (`trust.json`, tạo với `--include-signing-keys`) sang thiết bị trẻ em sau khi xác minh dấu vân
   tay ngoài băng (out-of-band). Trong bảng điều khiển phụ huynh tạo một mã ghép nối dùng một lần,
   sau đó trong cửa sổ terminal nâng cao chạy công cụ đăng ký đóng gói sẵn để chuẩn bị
   `%ProgramData%\OGK-Agent\service.json` và tệp bootstrap được bảo vệ (bỏ qua `--code` để nhập
   qua dấu nhắc mà không lưu vào lịch sử shell):

   ```powershell
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' enroll `
     --server https://192.168.1.10:8008/api/v1 `
     --ca-file C:\OGK\lab-ca.pem `
     --trust-bundle C:\OGK\trust.json `
     --dns-upstream 192.168.1.1 `
     --interface-index 12
   ```

   Đối với thiết bị mới hoàn toàn, công cụ sẽ đăng ký qua TLS đã ghim, chỉ in ra `device_id`/
   `child_id` mới (không bao giờ in token hay khóa bí mật) và chờ phụ huynh phát hành chính sách
   phiên bản 1 trong `/parent/`. Công cụ xác minh chính sách đã ký và thời gian máy chủ có xác thực
   trước khi ghi `service.json` và `bootstrap.json` dưới ACL chỉ dành cho `SYSTEM`/Administrators,
   từ chối ghi đè ngầm trạng thái hiện có, và không tạo `agent.sqlite3` hay bọc khóa DPAPI.
   `python_executable` được bỏ qua với bản đóng gói (tự khởi chạy chính tệp thực thi với
   `--companion`) và chỉ bắt buộc cho bản chạy từ mã nguồn (`python -m agent.enroll ... --python-executable C:\OGK\.venv\Scripts\python.exe`).
   Đường dẫn và tệp CA phải đọc được bởi SYSTEM; các bí mật chỉ được phép cho SYSTEM/Admin.
5. Trong cửa sổ terminal nâng cao chạy:

   ```powershell
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' --startup auto install
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' start
   sc.exe qc OGKAgentService
   ```

   Xác nhận chạy dưới `LocalSystem`, cấu hình đã ký/được bảo vệ, đường dẫn tệp nhị phân chính xác
   và không có vòng lặp khởi động lại mất kiểm soát. Quá trình cấp phát/bọc khóa DPAPI phải diễn ra
   dưới `SYSTEM`, không phải dưới tài khoản quản trị viên cài đặt. Sau khi cấp phát thành công, xóa
   an toàn tệp bootstrap dạng văn bản rõ. Chạy từ mã nguồn `python -m agent.windows_service` chỉ là
   phương án phát triển, không thay thế cho bằng chứng gói đóng gói.
6. **Quy trình cập nhật gói đóng gói lặp lại cho nhà phát triển (bảo toàn `%ProgramData%\OGK-Agent`):**
   Sử dụng trình cập nhật an toàn khóa tệp gọn nhẹ dành cho nhà phát triển
   [packaging/update-windows.ps1](../packaging/update-windows.ps1) (đây là công cụ hỗ trợ phát
   triển, tách biệt với trình cài đặt có hướng dẫn cho người dùng cuối bên dưới). Công cụ yêu cầu
   cửa sổ PowerShell nâng cao, xác minh gói `dist\OGK-Agent` mới biên dịch bằng
   `OGK-Agent.exe self-check` trước khi chạm tới bản cài đang chạy, dừng `OGKAgentService`, chờ
   trạng thái `Stopped` kèm không còn tiến trình `OGK-Agent` nào, thăm dò **mọi tệp hiện có** dưới
   `C:\Program Files\OGK-Agent` bằng handle ghi độc quyền trước khi sao chép
   (`tasklist /m servicemanager.pyd` chỉ được in làm ngữ cảnh chẩn đoán bổ sung và không bao giờ
   được coi là bằng chứng rằng mọi tệp đã mở khóa), đồng bộ gương bằng lệnh không thử lại có giới
   hạn `robocopy /MIR /R:0 /W:0 /COPY:DAT /DCOPY:DA` để giữ nguyên NTFS ACL đích và không đụng vào
   `%ProgramData%\OGK-Agent`, xác minh SHA-256 đã cài + `self-check` trước khi khởi động lại, và
   không bao giờ khởi chạy gói cập nhật dở dang hay tắt Event Log / các tiến trình không liên quan.

   Nguyên nhân xảy ra khóa tệp: pywin32 đăng ký `EventMessageFile = ...\servicemanager.pyd` tại
   `HKLM\SYSTEM\CurrentControlSet\Services\EventLog\Application\OGKAgentService`, do đó chạy
   `Get-WinEvent` trong cùng phiên PowerShell, mở sẵn Event Viewer, hoặc dịch vụ Windows Event Log
   (`svchost.exe`) có thể giữ `servicemanager.pyd` ánh xạ trong bộ nhớ sau khi dịch vụ đã dừng.
   Luôn chạy cập nhật từ một **cửa sổ PowerShell nâng cao mới** chưa từng gọi `Get-WinEvent` và đã
   đóng Event Viewer:

   ```powershell
   # Standard developer update (preserves startup type and %ProgramData%\OGK-Agent)
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1

   # Update and verify installed bundle, but leave OGKAgentService stopped
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -NoStart

   # If svchost.exe (Windows Event Log) holds a lock and reboot is required:
   # -PrepareRebootOnLock switches Automatic startup to Manual on lock so reboot
   # does not immediately auto-start OGKAgentService and recreate the same lock.
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -PrepareRebootOnLock
   Restart-Computer
   # After reboot, open a fresh elevated PowerShell (do not run Get-WinEvent first):
   powershell -ExecutionPolicy Bypass -File packaging\update-windows.ps1 -StartupType Automatic
   ```

   **Trạng thái xác minh trên Windows cho `packaging/update-windows.ps1`: đang chờ.**
   Chỉ mới chạy các kiểm tra bất biến tĩnh trên macOS (máy dựng macOS không cài `pwsh`). Cần xác
   minh trên Windows các bước: phân tích cú pháp PowerShell AST, kiểm tra nâng quyền/nguồn trực
   tiếp, chờ dừng dịch vụ/thoát tiến trình, phát hiện khóa độc quyền trên tệp bị khóa, xử lý lỗi
   `robocopy` có giới hạn, phục hồi khởi động lại `Automatic` → `Manual` → `Automatic`, bảo toàn
   ACL và bảo toàn `%ProgramData%\OGK-Agent`.

   **Chuyển đổi bản cài đặt hiện có cho bản đính chính đường dây nóng `tongdai111.vn`
   (không ghép nối lại, không xóa bộ đệm, không thay khóa hay đặt lại CSDL):**
   1. Nâng cấp và khởi động lại backend trước (đọc/xác minh các phong bì `LegacyPolicy` hiện có
      trên nguyên bản byte `"111.vn"` trong khi thực thi miễn trừ hiệu lực `tongdai111.vn` và từ
      chối `"111.vn"` ở các lần phát hành mới).
   2. Biên dịch lại và cập nhật gói Windows agent bằng `packaging\update-windows.ps1` rồi tải lại
      `browser-extension\` dạng unpacked (agent nâng cấp khởi động sạch từ chính sách cũ đã lưu đệm
      trong khi giữ nguyên thông tin xác thực, khóa DPAPI, hạn mức, outbox và lịch sử, đồng thời
      thực thi ngay `tongdai111.vn` mà không miễn trừ `111.vn` hay `vietsi.net`).
   3. Mở `/parent/` và phát hành phiên bản chính sách tiếp theo `vN+1` (`PolicyEditor` nạp chính
      sách cũ và gửi `"hotline_domain": "tongdai111.vn"`). Agent sẽ tải về và lưu bền vững `vN+1` ở
      lần đồng bộ kế tiếp.
   - *Giới hạn hoàn tác:* Chỉ có thể quay lui backend hoặc agent về bản dựng trước đính chính
     **trước khi** phát hành `vN+1`. Một khi `vN+1` (`"tongdai111.vn"`) đã được phát hành và lưu
     bền vững, các bản dựng trước đính chính không thể xác thực nó và cơ chế chống quay lui sẽ từ
     chối hạ xuống `vN`.

## Nghiệm thu tin cậy và thông tin xác thực (mốc 6)

- [ ] HTTPS/WSS thực tế chỉ chấp nhận CA đã cài + pin kỳ vọng, từ chối TLS 1.1, CA không tin cậy,
  pin lạ/đã nghỉ hưu **trước khi gửi thông tin xác thực**, từ chối chuyển hướng và proxy môi trường.
  Ghi nhận quan sát gói tin/endpoint không chứa token.
- [ ] Giai đoạn chồng lấp pin cũ/mới và khóa ký cũ/mới hoạt động; khi cho nghỉ hưu thì vật liệu cũ
  bị từ chối. Chính sách bị giả mạo/sai thiết bị/hết hạn/quay lui thất bại rõ ràng.
- [ ] `SYSTEM` mở lại được bộ đệm sau khi khởi động lại. Người dùng tiêu chuẩn và quản trị viên cài
  đặt dưới danh tính DPAPI khác không thể giải mã khóa của `SYSTEM`. Kiểm tra ACL sau khi thay thế
  cấu hình nguyên tử và tạo khóa/bộ đệm.
- [ ] Khi access token hết hạn sẽ xoay vòng refresh token một lần; phát lại sẽ thu hồi cả chuỗi.
  Xóa thiết bị, đặt lại PIN và ghép nối lại thu hồi các phiên/quyền tiện ích mở rộng liên quan. Tin
  cậy chứng chỉ trình duyệt và bàn giao PIN Chrome/Edge hoạt động không cần token của agent.

## Nghiệm thu dịch vụ, tính minh bạch hiển thị và phiên (mốc 7)

- [ ] Khởi động trước khi đăng nhập không thu thập/thực thi gì. Khi người dùng tiêu chuẩn đăng nhập,
  quan sát thông báo khởi động và biểu tượng vùng thông báo thật, kể cả trong khay tràn (overflow).
  Xác minh trẻ có thể mở xem thời gian còn lại, báo cáo, nhật ký kiểm toán và khiếu nại.
- [ ] Dừng/tắt/đóng băng ứng dụng đồng hành, gỡ biểu tượng của nó, khởi động lại Explorer và kiểm
  thử thiết lập ẩn biểu tượng. Quan sát khôi phục có giới hạn rồi dừng hiển thị rõ ràng trong hạn
  chót minh bạch đã thống nhất (15 giây); không có thực thi hay thu thập âm thầm kéo dài, và cơ chế
  phục hồi SCM không vô hiệu hóa lệnh dừng này.
- [ ] Các phiên khác không thể đọc tệp bàn giao hay tái sử dụng token loopback. Token xoay vòng khi
  khởi động lại dịch vụ/phiên và tệp bàn giao biến mất sau khi nhận. Từ chối kết nối từ xa, Origin/
  Host giả mạo và ID phiên không khớp.
- [ ] Đăng xuất, chuyển đổi người dùng nhanh và RDP/phiên đồng thời: phạm vi hỗ trợ là một phiên
  console hoạt động trên mỗi thiết bị; sai lệch phải dừng an toàn lượt chạy dịch vụ hiện tại, không
  quan sát người dùng khác. Ghi lại hành vi thực tế và khởi động lại qua thao tác quản trị viên nếu
  cần. Không tuyên bố hỗ trợ phiên đồng thời vượt quá phạm vi khai báo này.
- [ ] Dừng có trật tự, sập/khởi động lại và mất Explorer đều khôi phục DNS, không để lại ứng dụng
  đồng hành mồ côi hay quyền năng IPC đặc quyền.

## Đồng bộ hóa, ngoại tuyến và thời gian (mốc 8/9/10)

- [ ] Dùng đồng hồ bấm giờ/dấu vết đơn điệu để đo thời gian từ phát hành đến áp dụng ≤60s và lệnh
  khóa/mở khóa/cấp thêm khi đang kết nối ≤5s qua WSS thực, sau đó lặp lại trong lúc xả outbox, ngắt
  kết nối/kết nối lại và xoay vòng token. Thể hiện các trạng thái pending/applied/expired/failed,
  thứ tự lệnh khóa cũ và không cấp đúp thời gian sau khi chuyển phát trùng lặp.
- [ ] Đặt hạn mức 3 phút: thời gian ân hạn lưu công việc nằm trong phút cuối cùng, khóa đúng tại
  180s, không cộng thêm phút. Lượt chạy hạn mức dài riêng biệt hiển thị cảnh báo 10/5/1 phút. Lịch
  biểu cảnh báo 60s trước ranh giới và khóa trong vòng 5s sau mốc. Khóa khẩn cấp từ xa không thêm
  thời gian ân hạn. Bảo toàn các chức năng khẩn cấp của hệ điều hành.
- [ ] Đo 1 giờ hoạt động nhập liệu khi mở khóa bằng đồng hồ độc lập; sai số tuyệt đối ≤30 giây/giờ.
  Ngừng tính giờ sau 5 phút không có nhập liệu, kể cả khi đang phát video có âm thanh; thời gian khóa
  màn hình/ngủ cộng 0 giây. Việc tính giờ vẫn tiếp tục sau khi đăng xuất/hết hạn trình duyệt/bảng
  điều khiển và khi tắt tiện ích mở rộng. Thời gian tên miền thay thế quy gán trình duyệt; không bao
  giờ cộng thêm vào tổng device-seconds.
- [ ] Lặp lại qua ngủ/thức, khởi động lại tiến trình/dịch vụ, khởi động lại máy, mốc nửa đêm, chỉnh
  đồng hồ hệ thống +/-3h, đổi múi giờ hộ gia đình và khung giờ DST lặp/bỏ qua. Không đặt lại hằng
  ngày lần thứ hai; khởi động lại/đặt lại mơ hồ yêu cầu đối soát hoặc khôi phục cục bộ của phụ
  huynh. Phần cấp thêm hằng ngày hết hạn lúc nửa đêm giờ hộ gia đình.
- [ ] Ngắt mạng LAN trên cả hai thiết bị, sử dụng đồng thời, khởi động lại/reboot, kết nối lại theo
  cả hai thứ tự. Hạn mức trực tuyến là device-seconds dùng chung; bộ đếm ngoại tuyến độc lập và có
  thể dùng vượt mức. Tải lên/đối soát áp dụng mỗi khoảng đúng một lần và khi kết nối lại nếu đã hết
  hạn mức thì khóa kịp thời.
- [ ] Kiểm thử 7 ngày tin cậy ngoại tuyến bằng bộ giả lập thời gian trôi qua có kiểm soát trong
  phòng lab (ghi nhận phương pháp tách biệt với chỉnh đồng hồ hệ thống): mở khóa an toàn (fail-open)
  hiển thị rõ, giữ quyền truy cập khẩn cấp, không gia hạn chính sách lưu đệm. Khôi phục cục bộ bảo
  toàn hạn mức đã dùng/trạng thái chống phát lại. Các phép đo vật lý về thời gian trôi/ngủ/khởi động
  lại vẫn bắt buộc ngay cả khi bộ kiểm thử dài hạn đạt.
- [ ] Lấp đầy hàng đợi được bảo vệ tới 100 MiB và làm cũ mẫu quá 30 ngày tin cậy. Bảo toàn hạn mức,
  bằng chứng sự kiện trọng yếu và biên nhận; hiển thị trạng thái thu thập suy giảm và ghi nhận tổn
  thất lưu giữ, xả các ID ổn định đúng một lần.

## Ứng dụng và DNS (mốc 11/12)

- [ ] Trên các tiến trình kiểm thử vô hại thuộc sở hữu của trẻ, chặn theo tên HOẶC SHA-256 đã đăng
  ký, đổi tên tệp nhị phân và xác minh nhận diện mã băm, thay thế/cập nhật tệp và xác minh vô hiệu
  hóa bộ đệm. Đăng ký/cập nhật mã băm qua trình chỉnh sửa chính sách phụ huynh với
  `Get-FileHash -Algorithm SHA256`; tên tệp quen thuộc không phải là bằng chứng an toàn.
- [ ] Xác nhận lý do/tác giả hiển thị cho trẻ trước khi chấm dứt tiến trình. Mô phỏng lỗi từ chối
  truy cập/tệp thực thi không đọc được và mất ứng dụng đồng hành trong lúc băm: lỗi hiển thị rõ và
  dừng an toàn. Không bao giờ chấm dứt tiến trình khẩn cấp/hệ thống/phiên khác.
- [ ] Gắn kết UDP/TCP `127.0.0.1:53`; kiểm thử A/AAAA, chuỗi CNAME, hết hạn TTL, hết thời gian chờ
  và xung đột cổng. Xác minh cả hai card mạng IPv4/IPv6 và thượng nguồn LAN đã cấu hình.
- [ ] Điều khiển Secure DNS của Chrome/Edge làm mới chính xác và thiết lập trước đó được ghi nhận/
  khôi phục. Kiểm thử phạm vi vượt rào một cách trung thực: không tuyên bố ngăn chặn toàn diện mọi
  DoH/VPN tùy ý. Không phân loại đám mây, không chặn giải mã hay chuyển hướng HTTPS tùy ý. Từ chối
  truy vấn có giải thích của ứng dụng đồng hành ngay cả khi không có tiện ích mở rộng.
- [ ] Xác minh ánh xạ DNS SafeSearch của Google/Bing bằng `nslookup` **và trình duyệt**, bao gồm
  lỗi ánh xạ, lỗi/sập proxy, khởi động lại máy và khôi phục khi gỡ cài đặt.
- [ ] Thực thi tập mẫu chặn an toàn 50 tên miền: ≥48/50 (≥95%); chạy riêng 20 tên miền giáo dục:
  0/20 dương tính giả; và chạy riêng, báo cáo tập mẫu Phụ lục 60 mục (20 giáo dục, 10 giải trí thiếu
  nhi, 8 mạng xã hội, 7 trò chơi, 5 DoH, 10 mô phỏng bị chặn trung tính). Ghi lại chính xác tập dữ
  liệu/phiên bản, kết quả kỳ vọng/thực tế và chính sách cấu hình cho từng tập riêng biệt. Kết quả
  unit-test tổng hợp hiện tại không chứng minh khả năng lọc trên trình duyệt. Không bao giờ truy cập
  hay gửi tên miền người lớn thật. Duy trì 6 danh mục và ≥200 mục tuyển chọn. Khiếu nại không được
  lập tức bỏ qua quy tắc chặn.
- [ ] **Chặn điều hướng trang đã lưu đệm (đã triển khai trong `browser-extension/`; đang chờ nghiệm
  thu trực tiếp trên Windows Edge/Chrome — xem
  [extension-navigation-blocking.md](./extension-navigation-blocking.md)):**
  Xác minh chặn trang đã lưu đệm trước đó trên Chrome/Edge qua disk cache, memory cache, điều hướng
  Back/Forward (BFCache), các tab đang mở (cả hiện hành và chạy nền) và cập nhật chính sách trực
  tiếp (chặn và bỏ chặn), đồng thời bảo toàn các miễn trừ khẩn cấp/trường học bất biến NT6 và tương
  đồng với quyết định của `DomainFilter` phía agent. Xác minh trạng thái minh bạch `connected`/
  `offline_cached`/`expired`/`disconnected` (bao gồm hướng dẫn kết nối lại sau khi khởi động lại
  hoàn toàn trình duyệt), không trùng lặp thông báo ứng dụng đồng hành + tiện ích khi đang hoạt
  động, và cơ chế thực thi DNS độc lập của agent khi tắt hoặc gỡ tiện ích mở rộng.

## Vòng đời, gỡ cài đặt và khôi phục (mốc 14)

- [ ] Chèn dữ liệu hoạt động tổng hợp có mốc thời gian 90 ngày trừ/cộng 1 giây vào cơ sở dữ liệu
  phòng lab dùng một lần. Quan sát dọn dẹp tự động lúc khởi động/mỗi giờ và kích hoạt CLI; hoạt động
  gần đây còn nguyên, quy gán cũ bị xóa, kiểm toán/yêu cầu 90 ngày và bảo mật 30 ngày hết hạn. Không
  bao giờ chỉnh đồng hồ máy sản xuất hay đặt lại CSDL sản xuất.
- [ ] Trên cổng phụ huynh xóa hồ sơ trẻ khi một thiết bị trực tuyến và một thiết bị ngoại tuyến.
  Hoạt động, chính sách, yêu cầu, phiên, mã PIN và thông tin xác thực tiện ích/thiết bị phía máy chủ
  biến mất ngay lập tức; cả hai thiết bị hiển thị `pending wipe` cho đến khi áp dụng. Dữ liệu anh/
  chị/em còn nguyên. Các lần tải lên muộn ngoại tuyến và làm mới token không thể hồi sinh hồ sơ. Đưa
  thiết bị thứ hai trực tuyến trở lại sau khi access token hết hạn.
- [ ] Ngắt mạng sau khi xóa cục bộ nhưng trước khi gửi biên nhận; khởi động lại dịch vụ và xác nhận
  chỉ thử lại biên nhận hẹp rồi chuyển sang trạng thái `applied`. Phát lại biên nhận và thử dùng để
  tải lên: biên nhận trùng lặp thành công; tải lên bị từ chối. Kiểm tra outbox/lịch sử/bộ đếm/token
  được bảo vệ cục bộ đã mất sạch và DNS đã khôi phục.
- [ ] Hoàn tất kiểm thử hết hạn danh mục sao lưu và từ chối khôi phục/xóa từ tài liệu vòng đời.
  Không có hồ sơ đã xóa nào quay trở lại từ bản sao lưu cũ.
- [ ] Dừng bằng `OGK-Agent.exe stop`; xác minh thiết lập trình phân giải/trình duyệt đã khôi phục
  (kể cả sau mô phỏng sập/khởi động lại), sau đó chạy `OGK-Agent.exe remove`. Nếu khôi phục DNS thất
  bại, giữ lại tệp journal được bảo vệ và dùng các bước phục hồi trong tài liệu DNS/dịch vụ trước
  khi xóa tệp. Không bao giờ xóa tệp rollback journal trước.
- [ ] Khi SCM đã dừng/gỡ bỏ, quản trị viên xóa thư mục cài đặt, bộ đệm/bootstrap/handoff ProgramData
  được bảo vệ và mọi quy tắc tường lửa hay vật liệu tin cậy riêng của phòng lab chỉ cài cho ứng dụng
  này. Không xóa chứng chỉ dùng chung hay thiết lập tường lửa/DNS không liên quan. Xác nhận mạng
  bình thường, không còn tiến trình/dịch vụ/cổng lắng nghe/tác vụ phục hồi theo lịch nào và không
  còn dữ liệu người dùng sót lại.
- [ ] Cài đặt lại vào đường dẫn được bảo vệ mới yêu cầu đăng ký mới tường minh, bootstrap mới và sự
  đồng thuận; không đặt lại tombstone cũ hay dự phòng khóa sản xuất. Kiểm thử lỗi cài đặt/khởi động/
  nâng cấp và khôi phục qua trình khởi chạy mã nguồn/công cụ quản trị viên cục bộ mà không làm yếu
  TLS, ACL hay vận hành hiển thị rõ ràng.

## Cài đặt thân thiện, hướng dẫn làm quen và tính khả dụng bảng điều khiển (mã nguồn & kiểm thử tự động đã xong; xác minh trực tiếp trên Windows 10/11 x64 **đang chờ**)

Trạng thái: **mã nguồn & kiểm thử tự động đã hoàn tất (2026-12-16); xác minh trực tiếp trên
Windows 10/11 x64 đang chờ** (bắt buộc trước khi ký nghiệm thu phát hành Windows 10/11 x64 cuối
cùng). Công cụ đã triển khai: `backend/scripts/setup_server.py` (tự động gọi bởi
`KhoiDong_ChaMe.bat`/`.sh`), `packaging/install-windows.ps1`, `OGK-Agent.exe setup`
(`agent/setup_wizard.py`), `parent-app/onboarding-guide.js` và các cập nhật bảng điều khiển đáp ứng
(`v1-reports.js`, `v1.css`, `policy-editor.js`).

- [ ] Quy trình cài đặt Windows có hướng dẫn (`packaging/install-windows.ps1`) và trình hướng dẫn
  đăng ký (`OGK-Agent.exe setup`) cùng trình khởi chạy máy chủ có hướng dẫn (`KhoiDong_ChaMe.bat`)
  loại bỏ nhu cầu thường ngày phải chạy lệnh Terminal/PowerShell thủ công, sửa JSON thủ công, sao
  chép tệp thủ công hay chạy lệnh `icacls`/phân quyền thủ công trong thiết lập hộ gia đình thông
  thường.
- [ ] Luồng có hướng dẫn bảo toàn sự đồng thuận/nâng quyền tường minh của quản trị viên, tin cậy máy
  chủ do phụ huynh xác minh (xác nhận dấu vân tay SHA-256/SPKI pin ngoài băng trước khi gửi thông
  tin xác thực; không TOFU âm thầm hay tự cài tin cậy qua khám phá), ràng buộc DPAPI `LocalSystem`
  (`cache.key` do `SYSTEM` tạo trước khi dọn `bootstrap.json`) và ACL được bảo vệ, cùng vận hành
  hiển thị bắt buộc cho trẻ.
- [ ] Trình cài đặt/cập nhật có hướng dẫn (`packaging/install-windows.ps1`) dừng `OGKAgentService`,
  chờ `SERVICE_STOPPED` và không còn tiến trình `OGK-Agent` nào trước khi sửa tệp nhị phân, phát
  hiện khóa ngoài trên `servicemanager.pyd` / `_internal\*` (như tiến trình đọc `EventMessageFile`
  của Event Log), tránh ghi đè dở dang (hoán đổi bản phát hành bất biến `-UseVersionedRelease` hoặc
  hoán đổi hẹn lịch sau khởi động lại `-PrepareRebootOnLock`), yêu cầu tường minh quản trị viên khởi
  động lại khi tiến trình OS giữ khóa mà không tắt Event Log, và thiết lập phục hồi SCM an toàn
  (`failureflag 0`).
- [ ] Các kiểm tra tính khả dụng bảng điều khiển phụ huynh và trẻ em đạt trên trình duyệt máy tính
  và di động (làm mới trực tiếp liên lạc thiết bị và trạng thái lệnh/`error_code` mà không làm mất
  chỉnh sửa chính sách chưa lưu, danh sách hướng dẫn 4 bước trực tiếp, chỉ báo thay đổi chưa lưu,
  mẫu lịch biểu có sẵn, thẻ tóm tắt cho trẻ và thông báo trạng thái/lỗi rõ ràng).

## Quan sát tương thích riêng biệt (Windows ARM64 trong UTM — không thay thế nghiệm thu x64)

Quan sát ngày 2026-12-01 trên Windows ARM64 trong UTM chạy gói đóng gói biên dịch x64 (sau khi sửa
lỗi ghi nhật ký Uvicorn không có console trong `438102e`):

- `OGKAgentService` (`LocalSystem`) khởi động và giữ trạng thái `RUNNING` bằng gói cài đặt
  `C:\Program Files\OGK-Agent\OGK-Agent.exe`.
- Thông báo khởi động và biểu tượng khay hệ thống xuất hiện, bảng trẻ em mở được, thời gian còn lại
  giảm đúng, bảng điều khiển phụ huynh hiển thị liên lạc gần đây, và lệnh `+15 minutes` đã áp dụng
  và tăng thời gian còn lại. `bootstrap.json` đã bị xóa trong khi `agent.sqlite3`, `cache.key` và
  `service.json` vẫn nguyên vẹn.
- **Quan sát truy vấn DNS mới so với trang đã lưu đệm (2026-12-01):** Yêu cầu Edge ở trạng thái sạch
  tới tên miền bị chặn `example.com` bị DNS proxy của agent chặn (**thực thi DNS hoạt động cho các
  truy vấn mới đã kiểm thử**). Edge thông thường vẫn hiển thị `example.com` đã truy cập trước đó từ
  `(disk cache)` với `0 B` truyền tải mà không tạo truy vấn DNS (**chặn trang đã lưu đệm chưa giải
  quyết**, dự kiến xử lý bằng chặn điều hướng tiện ích trình duyệt song song với DNS agent độc lập).
- **Quan sát C1 từng phần (2026-12-02 – 2026-12-03):**
  - Kiểm tra miễn trừ đường dây nóng đã đính chính **đạt**: `tongdai111.vn` vẫn truy cập được dù có
    quy tắc chặn tường minh (trong khi `111.vn` và `vietsi.net` không được miễn trừ).
  - Tiện ích ở trạng thái `ON` đã chặn điều hướng lưu đệm tới `example.com` và điền sẵn biểu mẫu
    khiếu nại trẻ em; tuy nhiên các mục C1 còn lại vẫn ở trạng thái **chờ/từng phần** cho đến khi
    được xác minh lại trực tiếp trên Windows: chống trùng lặp thông báo khi tự động hoàn tất omnibox
    (`ex...`) so với thông báo dự phòng ở InPrivate/khi tắt tiện ích, phản hồi gửi yêu cầu khi phiên
    cũ/lỗi CSRF, kết nối lại sau khi tắt/bật tiện ích trên tab `/child/` đang mở sẵn, và kiểm tra
    xung đột chặn với `nt6_allowlist.school_portals` đã cấu hình.
- **Quan sát SafeSearch và tập mẫu DNS C2 (2026-12-03):**
  - **SafeSearch:** Kiểm tra DNS và trình duyệt của Google (`forcesafesearch.google.com`) và Bing
    (`strict.bing.com`) **đạt**.
  - **Lượt chạy tập mẫu #1 (lỗi gián đoạn):** `Set1-blocked_50`: `50/50 REFUSED`;
    `Set2-education_20`: `14 NXDOMAIN`, `1 timeout`, `5 ConnectionResetError`; `Set3 Appendix`:
    `60/60 ConnectionResetError`. Ngay sau đó, `OGKAgentService` vẫn giữ `RUNNING` với cổng UDP 53
    IPv4/IPv6 gắn vào PID `5080`; không cần khởi động lại, `nslookup` trả về `REFUSED` (tên miền
    tổng hợp bị chặn) và `NXDOMAIN` (tên miền giáo dục) qua cả agent lẫn thượng nguồn `192.168.64.1`,
    và không có lỗi mới tương ứng xuất hiện trong `startup-diagnostics.log`.
  - **Lượt chạy tập mẫu #2 (kiểm thử lại chẩn đoán có mục tiêu — đạt):** `Set1-blocked_50`:
    `50/50 REFUSED`; `Set2-education_20`: `20/20 NXDOMAIN` (`0/20` dương tính giả); `Set3 Appendix`:
    `60/60` khớp (`education 20/20 NXDOMAIN`, `child_entertainment 10/10 NXDOMAIN`,
    `social_media 8/8 REFUSED`, `games 7/7 REFUSED`, `doh 5/5 REFUSED`, `simulated_blocked_10 10/10
    REFUSED`). Không có khối `LIVE FAILURE DIAGNOSTIC` nào bị kích hoạt.
  - **Các điểm chưa chắc chắn còn lại của C2 và gia cố (cập nhật 2026-12-16):** Đợt timeout và
    `ConnectionResetError` ở Lượt #1 **không tái diễn** ở Lượt #2; nguyên nhân ứng viên (2) đã được
    xác nhận trong mã nguồn (`SyncEngine.accept_policy()` gọi `on_policy()` / `policy_changed` vô
    điều kiện khi gửi lại chính sách không đổi sau ngắt kết nối tạm thời, làm tháo dỡ và gắn lại
    `DNSProxy` cùng thiết lập DNS Windows). Đã sửa trong mã nguồn (`agent/sync_engine.py`,
    `agent/service_runtime.py`, `agent/dns_proxy.py`, `agent/startup_diagnostics.py`): gửi lại chính
    sách không đổi không còn kích hoạt `on_policy()`, cập nhật chính sách thực sự nay hoán đổi
    `DNSProxy.filter` tại chỗ qua `replace_filter()` mà không đóng cổng 53 hay đảo thiết lập DNS
    Windows, và các chuyển trạng thái vòng đời DNS thực thi đã ẩn thông tin nhạy cảm
    (`dns_proxy_started`, `dns_filter_reloaded`, `dns_visibility_suspended`/`resumed`,
    `dns_udp_recovery_scheduled`/`completed`, `dns_proxy_stopped`) được ghi vào
    `startup-diagnostics.log` mà không chứa bất kỳ tên miền truy vấn hay bí mật nào. Nguyên nhân ứng
    viên (1) và (3) vẫn được gắn đo đạc thay vì tuyên bố đã loại bỏ hoàn toàn cho đến khi xác minh
    trực tiếp trên Windows, và `dns_udp_connreset_disabled` qua `OGK-Agent.exe self-check --no-tk`
    vẫn **đang chờ** đến khi ghi nhận đầu ra Windows thực tế.
- **Điểm kiểm tra C3 số 1 — chặn tệp thực thi đổi tên theo SHA-256 (2026-12-03, tài khoản tương tác có quyền nâng cao):**
  - Mốc nền: tệp thực thi kiểm thử WinForms độc lập sao chép/đổi tên thành `game.exe` vẫn tiếp tục
    chạy khi chưa có quy tắc chặn kiểm thử (`BASELINE OK`).
  - Thực thi: sau khi đăng ký mã SHA-256 của nó dưới tên tiến trình khác là `enrolled_original.exe`
    và đồng bộ chính sách, khi khởi chạy `game.exe`, ứng dụng đồng hành hiển thị thông báo chặn và
    chấm dứt ứng dụng; `Get-Process game` không trả về kết quả nào.
  - Bằng chứng sự kiện: thông báo tiện ích đã kết nối xác nhận `type="blocked_app"`,
    `subject="game.exe"`, `duration_sec=0`.
  - **Chưa xác minh:** nghiệm thu dưới người dùng tiêu chuẩn (không phải quản trị viên), nghiệm thu
    trên Windows 10/11 x64 gốc và vô hiệu hóa bộ đệm mã băm khi thay thế/cập nhật tệp nhị phân vẫn
    **đang chờ**.
- **Đã giải quyết trong mã nguồn; đang chờ xác minh lại trực tiếp trên Windows — lệnh `add_15m` thất bại & hạch toán `v1_quota_grants` (quan sát 2026-12-03, sửa 2026-12-16):**
  - Sáu lệnh `add_15m` được phát trong ~22 giây cho thiết bị `1e1264e2-1b51-4e72-91ed-8c35ba2f6a5a`:
    các số thứ tự `8, 10, 11, 13` ghi nhận `status="applied"`, trong khi số thứ tự `9` và `12` ghi
    nhận `status="failed"` với `ack_error_code="untrusted_command_time"` (với seq `9`:
    `issued_at=2026-12-03T03:06:12.134977Z`, `ack_ts=2026-12-03T03:06:12.106484Z`; với seq `12`:
    `issued_at=2026-12-03T03:06:26.300436Z`, `ack_ts=2026-12-03T03:06:26.258645Z`; số thứ tự lịch
    sử `3` ngày `2026-12-02` cũng có cùng mẫu).
  - Kiểm tra chỉ đọc trên `v1_quota_grants` xác nhận cả hai lệnh thất bại (`seq 9` và `seq 12`) vẫn
    có các dòng `+900s` (tổng `+1800s`) được tính vào `limit_seconds` phía máy chủ (tổng `8100s`
    trong `v1_quota_grants` cho `2026-12-03` so với `6300s` trên 7 lệnh `applied`).
  - **Nguyên nhân gốc & bản sửa (2026-12-16):**
    1. `TrustedClock.reconcile()` neo `server_time` sau RTT của HTTP heartbeat, khiến `clock.now()`
       chậm hơn UTC máy chủ khoảng ~25–50 ms; việc chuyển phát WSS nhanh sau đó bị lỗi điều kiện
       `instant < command.issued_at` do không có dung sai lệch giờ. `CommandProcessor.apply()`
       (`agent/sync_engine.py`) nay cho phép dung sai lệch giờ có giới hạn 5 giây khớp với
       `TrustedClock.reconcile()`, đồng thời vẫn từ chối đồng hồ chưa chắc chắn sau khởi động lại,
       lệnh hết hạn và dấu thời gian tương lai >5 giây.
    2. `commands.create()` chèn `v1_quota_grants` ngay lúc phát lệnh mà không xóa hay loại trừ các
       khoản cấp thêm có `PendingCommand` kết thúc ở trạng thái `failed` hoặc `expired`.
       `backend/app/services/commands.py` và `backend/app/services/core.py` nay thu hồi các dòng
       `QuotaGrant` khi chuyển sang trạng thái kết thúc `failed`/`expired`, cho hết hạn các khoản
       cấp quá hạn trước khi cộng `limit_seconds`, khôi phục lũy đẳng khoản cấp nếu biên nhận
       `applied` đến muộn sau khi máy chủ cho hết hạn, và chủ động loại trừ mọi dòng `PendingCommand`
       lịch sử có trạng thái `failed`/`expired` qua `outerjoin` mà không cần đặt lại CSDL.
    3. Đã xác minh trên CPython 3.13.7/macOS (2026-12-16): toàn bộ pytest **382 passed, 1 skipped**
       (375 trong sandbox + 7 loopback/TLS), Node **22 passed, 1 skipped**, `pip check` đạt. Xác
       minh lại `add_15m` nhanh trực tiếp trên Windows đã **đạt** trên Windows 11 ARM64 (2026-12-19,
       xem dưới); xác minh lại trên Windows 10/11 x64 gốc vẫn **đang chờ**.
- **Lượt chạy tương thích & hồi quy toàn diện trên ARM64 (2026-12-16 – 2026-12-19, Windows 11 Home Build 26300 `Arch=ARM64`, Python 3.13.17 64-bit, Node v26.14.0, Edge `159.0.4402.55`, chưa cài Chrome):**
  - **Preflight & Tự kiểm tra gói (`OGK-Agent.exe` SHA-256 `9F7D042FCC57F47434B1FCCB2291FED18BBEC120A5B1241843516AB90455F2A5`):**
    PowerShell AST **0 lỗi cú pháp** trên `install-windows.ps1`, `update-windows.ps1`,
    `build-windows.ps1`, `run-windows-acceptance.ps1`. `self-check` **đạt** với
    `dns_udp_connreset_disabled=True`, `dns_ipv6_listening=True`, `dns_in_place_reload=True`,
    `command_skew_guard=True`.
  - **Máy chủ có hướng dẫn & trình cập nhật an toàn khóa tệp:** `backend.scripts.setup_server --launch`
    đã cấp phát HTTPS/khóa/public-trust sạch trên macOS; `install-windows.ps1 -Mode Update` đã dừng
    `OGKAgentService`, xác nhận 0 tiến trình `OGK-Agent` còn lại và 0 tệp bị khóa, bảo toàn
    `C:\ProgramData\OGK-Agent`, xác minh `self-check` sau cài đặt và khởi chạy `OGKAgentService`
    (`LocalSystem`, Session 0 + ứng dụng đồng hành Session 1 chạy sạch với bản sửa
    `CREATE_NO_WINDOW` `1f7b49f`).
  - **DNS, SafeSearch, NT6 & Lưu giữ (`run-windows-acceptance.ps1`):** `Set1 blocked_50`:
    **50/50 REFUSED (0 lỗi)**; `Set2 education_20`: **0/20 REFUSED (0 lỗi)**; Google & Bing
    SafeSearch **PASS**; `tongdai111.vn` **`NOERROR` PASS**; chênh lệch `startup-diagnostics.log`
    trong lượt chạy tập mẫu: **0 dòng khởi động lại/lỗi mới**; CLI Lưu giữ 90 ngày dùng một lần
    **PASS** (`v1_activity: 1` đã xóa, `keep.example` còn nguyên).
  - **Các bộ kiểm thử tự động trên Windows:** `pip check` sạch; kiểm thử Node **24/24 passed (0
    skipped, bao gồm bài kiểm thử trình duyệt headless thực)** ngày 2026-12-19 (và nới ngưỡng bộ
    định thời 15.6 ms của Windows trong `076c8d2`); Windows `pytest -v` **392 passed, 0 failed**
    (`112.40 s`, sau khi sửa các khẳng định cố định ngày trong tuần ở `e2c5b85` và bổ sung bài kiểm
    thử trước khi khóa + độ bền heartbeat).
  - **Kiểm tra tiện ích mở rộng Edge Giai đoạn C1 & NT5/NT6:** Cả 6 hạng mục đều **đạt** (disk
    cache, tab đang mở, BFCache, chống trùng lặp omnibox so với dự phòng InPrivate, bỏ chặn + miễn
    trừ `tongdai111.vn`/cổng trường học so với chặn `111.vn`/`vietsi.net`, phản hồi lỗi nội tuyến khi
    phiên cũ/CSRF, gắn lại cầu nối sau tắt/bật, thông báo `OFF` khi khởi động lại toàn bộ trình
    duyệt và tương đồng báo cáo thẻ tóm tắt phụ huynh/trẻ em).
  - **Bằng chứng Khối 2 tự động (`run-windows-block2.ps1`, `ogk-block2-evidence-20261219-141056` & `ogk-block2-evidence-20261219-151746`):**
    - 6× `add_15m` nhanh: **PASS — 6/6 `applied`**, `0` lỗi `untrusted_command_time`, độ trễ
      **`min=646 ms, max=3,038 ms`** (≤5s).
    - Phát hành chính sách → nạp lại DNS tại chỗ: **PASS — `v34` đồng bộ trong `51.7 s`** (≤60s) qua
      `dns_filter_reloaded` mà không rơi cổng 53.
    - Tệp thực thi đổi tên theo SHA-256 C3 (`game.exe` đăng ký dưới `enrolled_original.exe`): mốc
      nền **PASS**, chấm dứt trong vòng 10s **PASS**, vô hiệu hóa bộ đệm mã băm khi thay thế tệp
      nhị phân (`v2` tiếp tục chạy 5s với SHA-256 mới) **PASS**.
    - Minh bạch hiển thị & phục hồi M7: khôi phục sau khởi động lại Explorer **PASS**
      (`Service=Running`, `OGKProcesses=2`), tắt ứng dụng đồng hành → dừng dịch vụ **PASS (`7.6 s`,
      ≤15s)**, phục hồi SCM **không** khởi động lại sau 10s **PASS**, DNS khôi phục khỏi `127.0.0.1`
      (`8=192.168.64.1`) **PASS**.
    - Lùi đồng hồ `-3h` M10: **PASS** (`used_before=2711s`, `used_after=2711s`, đồng hồ đã khôi
      phục).
    - Dừng có trật tự hoàn tác DNS & Secure DNS: **PASS** (`8=192.168.64.1`,
      `EdgeDoH=(absent/restored)`, `ChromeDoH=(absent/restored)`).
    - Từ chối ACL với tài khoản tiêu chuẩn không phải quản trị viên `child-test`
      (`ogk-block2-evidence-20261219-151746`): **PASS** (`InAdministrators=False;
      ProgramDataDenied=True; ProgramFilesWriteDenied=True`).
  - **Kiểm tra giải thích trước khi khóa, cảnh báo/khóa hạn mức & khởi động lại trước đăng nhập (2026-12-19 – 2026-12-21):**
    - Khóa tại ranh giới lịch biểu (`1f1c17c`): xác nhận trực quan rằng cửa sổ giải thích tiếng Việt
      nổi trên cùng (`"Đã đến giờ nghỉ theo lịch. Máy sẽ khóa sau vài giây."`) hiển thị rõ khoảng ~3
      giây trước khi khóa Windows gốc (`LockWorkStation`), đồng thời cơ chế khóa khi kết nối lại
      heartbeat + thời gian lùi thử lại 10s + chẩn đoán đã được gia cố trong `d7b2d71`.
    - Cảnh báo hạn mức trực tiếp & khóa đúng hạn (2026-12-21, `v49` `weekday_seconds=660` → khôi
      phục `v51` `5400` s): xác nhận popup cảnh báo 1 phút tiếp theo là popup giải thích tiếng Việt
      3 giây và khóa Windows gốc đúng ranh giới hạn mức (`660 s` / `664 s` tích lũy), kèm xác minh
      `node --test` sạch sau `076c8d2`.
    - Khởi động lại Windows thực tế kèm chờ 15–20 giây trước đăng nhập (2026-12-21): **PASS** —
      không có lỗi `WTSQueryUserToken (1008)` trước đăng nhập khi boot; journal khôi phục DNS lúc
      tắt máy được phát lại sạch khi khởi động (`15:42:27Z event=dns_proxy_started port=53
      ipv6_listening=True udp_connreset_disabled=True`) và heartbeat hoạt động trở lại
      (`22:43:08+07:00`). Ghi nhận lỗi `ImportError` lúc tắt máy do nạp lười `win32event` trong quá
      trình đóng OS; đã sửa bằng cách nạp trước `win32event` trong `launch_companion` và bọc bảo vệ
      `stop_companion`.
- Các ghi chú tương thích này được ghi nhận riêng biệt; **toàn bộ** các mục danh sách kiểm tra
  Windows 10/11 x64 (`AMD64`) gốc bên trên, kiểm tra độ chính xác 1 giờ vật lý, trình diễn hai thiết
  bị và kiểm tra trình duyệt Chrome vẫn **đang chờ**.

### Đợt 4 Giai đoạn 1 — Xác minh sơ bộ trên Windows ARM64 (`546fad2`, 2026-12-24)

> **Trạng thái:** **Chỉ là xác minh sơ bộ trên Windows ARM64** (máy ảo UTM,
> `Microsoft Windows 11 Home Build 26300`, `Arch=ARM64`, Python x64 `3.13.17` dưới lớp giả lập
> Prism, Node `v26.14.0`, Edge `159.0.4402.78`, `Chrome=not-found`). **`F-P0-05` vẫn OPEN** cho đến
> khi Giai đoạn 2 được thực thi trên phần cứng/máy ảo Windows 10/11 Intel/AMD `AMD64` gốc.

- **Các lỗi độc lập kiến trúc đã phát hiện & sửa trong Giai đoạn 1:**
  1. `546fad2`: `design-system/generate.py --check` thất bại trên bản checkout Git CRLF của Windows
     và in đường dẫn dấu gạch chéo ngược (`\`). Đã sửa bằng chuẩn hóa `\r\n` → `\n` khi kiểm tra văn
     bản và xuất `.as_posix()` + bài kiểm thử hồi quy CRLF.
  2. `5cc9af2`: `backend/app/bootstrap.py:113` phát sinh `NameError: name 'os' is not defined` khi
     khởi chạy máy chủ HTTPS v1 đã cấp phát thực tế (kiểm tra `MMT_ENABLE_LEGACY_DISCOVERY`). Đã sửa
     bằng import `os` + bài kiểm thử hồi quy khởi chạy đã cấp phát.
  3. `88afa4d`: `packaging/run-windows-block2.ps1` nay chấp nhận biến môi trường tùy chọn
     `OGK_TEST_PARENT_PW` (vẫn bị xóa trong `finally`) để các lượt chạy SSH không tương tác hợp lệ
     không bị treo ở `Read-Host -AsSecureString`.
  4. `8dca802`: Điều tra độ trễ dừng do mất hiển thị `22.0 s` (không phải do giả lập):
     `CompanionBridge.visible()` vẫn giữ `True` trong `6 s` sau `last_seen`, và
     `AgentService.supervise()` chỉ mới bắt đầu bộ đếm `recovery_seconds` `15 s` *sau khi*
     `visible()` chuyển sang `False` (`6 s + 15 s + ~1 s tháo dỡ = ~22 s`), gây thất bại tất định
     với ngưỡng `<= 20 s` của bộ kiểm thử. Đã sửa `supervise()` để neo `missing_since` tại
     `bridge.last_seen` khi `icon_visible` từng là `True` và heartbeat ngừng lại (trong khi vẫn giữ
     đủ cửa sổ phục hồi `15 s` khi khởi động lại Explorer), kèm unit test hồi quy.
- **Ma trận Giai đoạn 1 ARM64 trực tuyến & ngoại tuyến (`ogk-utm`, `192.168.64.2`, CSDL kiểm thử cô lập):**
  - `Preflight` (`run-windows-acceptance.ps1`): **PASS** (`exit 0`, cảnh báo `[WARN-NON-X64]`, toàn bộ 5 kiểm tra AST `.ps1` `0` lỗi).
  - `Tests` (`pip check`, `pytest`, `Node`): **PASS** (`460/460` Windows `pytest`, `0` skipped; `36/36` Node).
  - `Service` & `Retention`: **PASS** (`LocalSystem=True; Running=True`, `bootstrap.json=False`, cô lập DPAPI `LocalSystem`, lưu giữ 90 ngày dùng một lần).
  - `build-windows.ps1` & `install-windows.ps1 -Mode Update -UseVersionedRelease`: **PASS** (`exit 0`, `OGK-Agent-Windows.zip` SHA-256 `4a829c76...`, cập nhật `2000/2000` tệp, `self-check` đạt, bảo toàn `C:\ProgramData\OGK-Agent`; biên dịch bằng các wheel x64 dưới giả lập Prism — bản dựng `AMD64` gốc vẫn bắt buộc ở Giai đoạn 2).
  - **DNS 3 tập mẫu trực tuyến, SafeSearch & NT6 (`v52`):** **PASS (0% chặn nhầm)** — `blocked_50` **50/50 `REFUSED`**, `education_20` **20/20 `NOERROR`+answers** (`0` `REFUSED`), Appendix `education` **20/20**, `social_media` **8/8**, `games` **7/7**, `doh` **5/5**, `simulated_blocked_10` **10/10**, Google & Bing SafeSearch `CNAME/A/AAAA` **PASS**, NT6 `tongdai111.vn` `NOERROR`+1 answer **PASS**, `0` lỗi chẩn đoán. *(Lưu ý: trong lượt chạy đầu `dictionary.com` trả về `SERVFAIL` thượng nguồn — không phải `REFUSED` — và phân giải sạch khi chạy lại; trong lượt chạy thứ hai có 1 tên miền `child_entertainment` gặp `SERVFAIL` thượng nguồn tạm thời, vẫn `0` `REFUSED`. Không có trường hợp chặn dương tính giả nào xảy ra.)*
  - **Độ trễ lệnh khẩn cấp & Cấp thêm thời gian (`RapidAdd15m`):** **PASS** (`6/6 applied`, `0` lỗi, **`min=87 ms, max=2935 ms`** ≤ 5 s).
  - **Phát hành chính sách → Đồng bộ tại chỗ (`AppBlock`):** **PASS** (`v53` đồng bộ trong `21.1 s` ≤ 60 s).
  - **Lọc ứng dụng & Khớp SHA-256 (`AppBlock`):** **PARTIAL** — Mốc nền (`game.exe` được phép) **PASS**, vô hiệu hóa bộ đệm mã băm (`v2` được phép) **PASS**; `C3 Renamed SHA-256 Termination` trả về `FAIL` qua SSH Session 0 vì `Start-Process` khởi chạy `game.exe` trong Session 0 trong khi `WindowsProcesses` cố ý chỉ giám sát Session 1 tương tác. Bắt buộc thực thi từ cửa sổ PowerShell desktop tương tác ở Giai đoạn 2.
  - **Lùi đồng hồ (`ClockTamper`, `-3h`):** **PASS** (`used_before=303s == used_after=303s`, đồng hồ đã khôi phục, xác minh `SecurityEvent` loại `clock_rollback` trong bảng `v1_security` phía máy chủ).
  - **Lưu đệm ngoại tuyến, Mở khóa an toàn 7 ngày & Phục hồi kết nối lại:** **PASS** — Xác minh fail-open 7 ngày trên bộ đệm hết hạn `2026-12-01`; xác minh thực thi DNS lưu đệm ngoại tuyến (`facebook.com`/`roblox.com` `REFUSED`, `tongdai111.vn`/`khanacademy.org` `NOERROR`) khi dừng backend; xác minh tự động `401` → `POST /api/v1/auth/refresh` (`200 OK`) → heartbeat + kết nối lại WSS `/api/v1/commands` khi backend hoạt động trở lại.
  - **Minh bạch hiển thị & Hoàn tác DNS (`DnsRollback`, `Visibility`):** **PARTIAL (bản sửa `8dca802` đã xác minh trong mã; chờ xác minh trực tiếp trên tệp `.exe` Windows biên dịch lại ở Giai đoạn 2)** — Khôi phục khởi động lại Explorer **PASS**, không lặp SCM **PASS** (`stayed_stopped_after_10s=True`), hoàn tác DNS/DoH khi dừng có trật tự & dừng do mất hiển thị **PASS** (`8=192.168.64.1`); độ trễ dừng là `22.0 s` trước `8dca802` (`8.2 s` khi chạy lại chồng lên khôi phục Explorer). `8dca802` loại bỏ việc chờ kép 6 s + 15 s trong mã và unit test (`test_supervise_visibility_stop_anchors_at_last_heartbeat_avoiding_6s_plus_15s_double_wait`), đang chờ thực thi trực tiếp trên tệp thực thi `AMD64` gốc mới biên dịch.
  - **Kiểm tra ACL người dùng tiêu chuẩn (`Acls`):** **PARTIAL** — `child-test` `InAdministrators=False` **PASS**; tiến trình kiểm tra trẻ em trong Session 0 thoát với mã `-1073741502` qua SSH không tương tác (bắt buộc chạy tương tác ở Giai đoạn 2).
  - **Cài đặt sạch (`CaiDat_MayCon.bat` / `/kids/`), Kiểm tra trực tiếp tiện ích Chrome + Edge, Đồng hồ bấm giờ 1 giờ, Bản dựng `AMD64` gốc, Trình diễn hai thiết bị:** **CHƯA CHẠY** ở Giai đoạn 1 (`Chrome=not-found` trên VM; yêu cầu desktop tương tác & phần cứng `AMD64` gốc ở Giai đoạn 2).

### Đợt 4 Giai đoạn 2 — Quy trình bàn giao `AMD64` gốc tái lập được cho thành viên nhóm (`F-P0-05`)

> **Tài liệu bàn giao khép kín cho thành viên nhóm:** Xem [docs/windows-amd64-handoff.md](./windows-amd64-handoff.md) để lấy đầy đủ cẩm nang sao chép-chạy ngay cho bản dựng `AMD64` gốc, bộ kiểm thử tự động, kiểm thử desktop thủ công, thu thập bằng chứng và dọn dẹp.

Chạy trên một máy tính **Windows 10/11 Intel/AMD x64 (`AMD64`) gốc** (kèm một máy tính/máy ảo
Windows x64 thứ hai cho Trình diễn hai thiết bị) chỉ dùng dữ liệu kiểm thử tổng hợp:

1. **Điều kiện tiên quyết (PowerShell nâng cao trên Windows 10/11 `AMD64` gốc):**
   - Cài Python 3.13 x64 (có Tk), Node.js LTS, Google Chrome và Microsoft Edge.
   - Clone/checkout đúng commit ứng viên phát hành (`git checkout main` tại `>= 546fad2`).
   - Tạo `.venv`: `py -3.13 -m venv .venv`, sau đó cài các bộ gói đã khóa:
     `.\.venv\Scripts\python.exe -m pip install -r requirements\backend.txt -r requirements\windows-agent.txt -r requirements\dev.txt`.
2. **Biên dịch tạo phẩm phát hành `AMD64` thực sự:**
   - `powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1`
   - Xác minh `exit 0`, `dist\OGK-Agent\OGK-Agent.exe self-check`, `dist\windows-bundle-sha256.csv` và `dist\OGK-Agent-Windows.zip`.
3. **Khởi chạy máy chủ HTTPS mạng LAN tin cậy (máy phụ huynh hoặc CSDL dùng một lần riêng):**
   - Chạy `KhoiDong_ChaMe.bat` (hoặc `.\.venv\Scripts\python.exe -m backend.scripts.setup_server --launch`) với một CSDL kiểm thử dùng một lần mới và xuất `public-trust\`.
4. **Cài đặt có hướng dẫn sạch & Đăng ký thiết bị (Thiết bị trẻ em #1 + #2):**
   - Tạo tài khoản cục bộ không phải Admin `child-test`.
   - Kiểm thử `packaging\CaiDat_MayCon.bat` (nhấp đúp không nâng quyền → UAC) và luồng tải xuống `/kids/`; hoàn tất đăng ký và phát hành chính sách `v1` trong `/parent/`.
   - Xác minh `install-windows.ps1 -Mode Update` (và `-UseVersionedRelease`) bảo toàn `%ProgramData%\OGK-Agent`.
5. **Chạy các bộ kiểm thử `AMD64` gốc tự động (với `child-test` đã đăng nhập & mở khóa):**
   - `powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All` (xác nhận **không có** cảnh báo `[WARN-NON-X64]`, `0` lỗi, `exit 0`: Preflight, Service/DPAPI, DNS 3 tập mẫu + SafeSearch + NT6, Retention, 460/460 `pytest`, 36/36 Node).
   - `powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All` (xác nhận `0` lỗi, `exit 0`: `RapidAdd15m` ≤5s, `Acls`, `AppBlock` đổi tên SHA-256 & vô hiệu hóa bộ đệm ≤60s, `Visibility` ≤20s & không lặp SCM, `ClockTamper` `-3h`, `DnsRollback`).
6. **Thực thi quan sát & đo đạc thủ công:**
   - Tiện ích mở rộng unpacked trên Chrome + Edge (`blocked.html` cho disk/memory/BFCache, SafeSearch, không trùng popup ứng dụng đồng hành, từ chối origin chưa ghim).
   - Đồng hồ bấm giờ 1 giờ vật lý (`≤ ±30 s/hr` gồm loại trừ nhàn rỗi >5 phút & khóa màn hình), hạn mức 3 phút + kích hoạt lại cảnh báo `+15m`, khóa ranh giới lịch biểu (`≤5 s`), phục hồi khởi động lại ngoại tuyến, và Trình diễn hai thiết bị (hạn mức dùng chung, đối soát dùng vượt ngoại tuyến, xóa dữ liệu trực tuyến+ngoại tuyến, khôi phục DNS khi gỡ cài đặt sạch).
7. **Ghi nhận bằng chứng:** Dán toàn bộ thời gian đo được, phiên bản OS/trình duyệt, SHA-256 của `OGK-Agent-Windows.zip` và kết quả `summary.md` của các bộ kiểm thử vào tệp này rồi đóng `F-P0-05` trong [docs/audit.md](./audit.md).

## Trình diễn hai thiết bị thủ công và ký nghiệm thu

1. Ghi nhận sự đồng thuận, phiên bản và bằng chứng cài đặt/tin cậy. Trình diễn cả hai biểu tượng
   khay hệ thống thật, tính minh bạch cho trẻ và không có hoạt động lén lút/kiểm tra nội dung.
2. Hiển thị hạn mức dùng chung trực tuyến của một trẻ trên hai thiết bị; chứng minh việc sử dụng
   đồng thời trừ hai device-seconds mỗi giây và báo cáo ứng dụng/tên miền tách biệt khớp nhau giữa
   phụ huynh và trẻ em, bao gồm yêu cầu và nhật ký kiểm toán chính sách.
3. Phát hành chính sách; bấm giờ ≤60s. Gửi lệnh khóa và `+15m`; bấm giờ ≤5s và chứng minh chuyển
   phát đúng một lần. Thực hành lịch biểu, chặn ứng dụng/tên miền an toàn, giải thích, khiếu nại và
   miễn trừ bất biến cho đích khẩn cấp bất cứ khi nào có thể duyệt web. Ghi nhận trung thực rằng khóa
   Windows gốc bảo toàn các chức năng khẩn cấp của OS nhưng ngăn truy cập trình duyệt thông thường
   trên cùng thiết bị; một thiết bị khẩn cấp riêng là phương án dự phòng vận hành, không phải bằng
   chứng tuân thủ nếu SPEC NT6 yêu cầu truy cập trang web ngay khi đang khóa.
4. Ngắt mạng cả hai thiết bị, trình diễn sử dụng ngoại tuyến độc lập/chấp nhận khả năng dùng vượt
   mức, khởi động lại, kết nối lại, loại bỏ trùng lặp và đối soát mà không cấp thêm hạn mức mới.
5. Xóa hồ sơ khi một thiết bị ngoại tuyến; trình diễn xóa ngay phía máy chủ, trạng thái `pending
   wipe`, cách ly lượt tải lên, xóa khi kết nối lại và biên nhận bền vững.
6. Gỡ cài đặt trên cả hai thiết bị và chứng minh khôi phục DNS/mạng bình thường. Ghi lại toàn bộ giá
   trị đo được và các lỗi chưa giải quyết. Ký nghiệm thu phát hành yêu cầu đạt mọi dòng Windows
   10/11/trình duyệt liên quan bên trên, gói thư mục biên dịch thực tế trên Windows và màn trình
   diễn hai thiết bị này; riêng kiểm thử tự động trên macOS không thể đóng các cổng đó.

### Đợt 4 Giai đoạn 2 — Thực thi phòng lab AMD64 (2026-12-26 đến 2026-12-27)

**Cổng phát hành `F-P0-05` vẫn OPEN.** Bản checkout kiểm thử
`17b5cd2131e81fa5eb8c1a4b71edbc7588f0abaa` trên VirtualBox bật AMD-V gốc trên máy chủ AMD Ryzen 7
5800H. Máy ảo trẻ em chạy Windows 10 Home x64 build 19045 với Python 3.13.14 (64-bit, Tk 8.6),
Node 26.15.1 (x64), Git 2.56.1, Chrome 159.0.8154.113 và Edge 159.0.4402.78. Các snapshot phòng lab
`S0-clean`, `S1-built` và `S2-enrolled` cô lập các thay đổi kiểm thử.

| Hạng mục bàn giao | Kết quả | Bằng chứng |
| --- | --- | --- |
| Bản dựng gốc và tải xuống | PASS | Biên dịch và tự kiểm tra đầy đủ đều đạt, bao gồm toàn bộ 13 tài sản thiết kế. PE machine `0x8664`. Tệp ZIP và bản sao tải qua trang HTTPS `/kids/` có SHA-256 `2bf61482e794f83a2688ecfdd1a9f11f3b4b0200f283c68721fe1ee71af6e71c`. Tệp thực thi có SHA-256 `00253107edb57f6cdda38a4629286411635b40d143c189ba00a237ceb59891f8`. |
| Triển khai mạng LAN tin cậy | PASS | Máy phụ huynh Linux sử dụng mã cấp phát HTTPS của dự án và CSDL dùng một lần trên mạng VirtualBox host-only LAN. `https://192.168.56.1:8008/kids/` cung cấp trình cài đặt và gói tin cậy công khai. Dấu vân tay chứng chỉ `0A:7E:A9:3F:77:25:58:C9:63:C4:34:BE:3C:8F:08:42:0E:99:1B:5F:78:36:5D:D0:5B:0C:9C:78:E4:E9:15:FB` đã được đối chiếu với trình hướng dẫn trước khi ghép nối. |
| Tệp batch cài đặt có hướng dẫn | FAIL | Tệp `CaiDat_MayCon.bat` đóng gói đã chấp nhận UAC và sao chép các tệp thực thi hợp lệ. CMD báo `'Quan' is not recognized` trong menu và `. was unexpected at this time.` trước khi mở trình hướng dẫn. Lệnh `OGK-Agent.exe setup --trust-dir` đã ghi tài liệu mở được trình hướng dẫn và cho phép tiếp tục các kiểm tra còn lại. |
| Đăng ký và cập nhật | PASS | Máy phụ huynh cô lập phát hành chính sách đã ký v1. Ứng dụng đồng hành hiển thị và dịch vụ `LocalSystem` khởi chạy từ Program Files, và bước thiết lập đã xóa tệp bootstrap. `Update -UseVersionedRelease -SkipWizard` bảo toàn khóa bộ đệm ProgramData và cấu hình dịch vụ. Không phát sinh khóa tệp buộc dùng nhánh dự phòng thư mục theo phiên bản. |
| Khối 1 preflight, dịch vụ, lưu giữ và DNS | PASS | AMD64 gốc và cả năm kiểm tra PowerShell AST đều đạt. DPAPI tài khoản dịch vụ từ chối người dùng tương tác. Tập mẫu bị chặn trả về 50/50 REFUSED, tập mẫu giáo dục phân giải 20/20 không chặn nhầm, mọi nhóm Appendix đều đạt, CNAME/A/AAAA của Google và Bing đạt, NT6 phân giải được, và nhật ký chẩn đoán DNS không có mục mới nào. Lưu giữ 90 ngày cô lập và pip check đều đạt. |
| Khối 1 Windows pytest | PASS | 462 passed, kèm 8 cảnh báo, trong 257.46 giây. |
| Khối 1 Windows Node | FAIL khi chạy Edge mặc định; chạy lại bằng Chrome PASS | Lệnh Khối 1 nguyên bản cho 35 passed và 1 failed. Bài kiểm thử trình duyệt thật báo `Browser exited early (0)`. Dùng Chrome đã cài làm trình duyệt của trình chạy kiểm thử trong một lượt Windows riêng đạt 36/36 mà không sửa tệp kiểm thử. |
| Khối 2 cấp thêm nhanh và ACL | PASS | Sáu lần cấp thêm áp dụng trong 63–2,865 ms. Windows từ chối người dùng tiêu chuẩn `child-test` cả liệt kê ProgramData lẫn ghi vào Program Files. |
| Khối 2 bộ lọc ứng dụng SHA-256 | PASS | Đồng bộ chính sách mất 21.9 s. Ứng dụng v1 đổi tên bị chấm dứt trong vòng 10 s, sau đó bản thay thế v2 tại cùng đường dẫn tiếp tục chạy 5 s. Các kiểm tra tương tự đạt với `Tro chơi đổi tên.exe`, đồng bộ chính sách trong 1.8 s. |
| Khối 2 dừng do mất hiển thị (`8dca802`) | PASS | Explorer khởi động lại trong khi dịch vụ vẫn tiếp tục chạy. Sau khi chấm dứt ứng dụng đồng hành, dịch vụ dừng trong 15.8 s, vẫn giữ trạng thái dừng ở mốc quan sát SCM 10 s và khôi phục DNS card mạng. |
| Khối 2 lùi đồng hồ | PARTIAL | Bộ kiểm thử đạt mục kiểm tra không nạp lại hạn mức với 653 s trước và 664 s sau khi đổi đồng hồ 3 giờ. Đồng hồ đã được khôi phục và backend ghi nhận các sự kiện `clock_rollback`. Hai số đọc báo cáo chênh nhau 11 s, nên lượt chạy này để mở tiêu chí bằng nhau tuyệt đối của tài liệu bàn giao. |
| Khối 2 dừng có trật tự | PASS | DNS card mạng được khôi phục khỏi loopback, và các giá trị chính sách DoH của Edge và Chrome trở về trạng thái vắng mặt ban đầu. |

| M1 Tiện ích mở rộng Chrome và Edge | PARTIAL | Cả hai trình duyệt nạp được tiện ích unpacked, chấp nhận mã PIN thiết bị, kết nối tiện ích và chuyển hướng tới `blocked.html`. Cả hai URL ghi nhận chỉ chứa hostname và siêu dữ liệu chính sách, không có đường dẫn hay truy vấn gốc. Chuyển đổi chính sách trực tiếp trên Chrome cũng phát sinh một popup ứng dụng đồng hành trước khi chuyển hướng. Các biến thể bộ đệm, khởi động lại trình duyệt và toàn bộ ma trận dự phòng/miễn trừ vẫn còn mở. |
| M2 Cảnh báo hạn mức, khóa và mở khóa | FAIL | Biên nhận khóa và mở khóa khẩn cấp đến trong 3.294 s và 1.132 s, và lệnh khóa khẩn cấp hiển thị màn hình khóa Windows. Chính sách 180 s hiển thị cảnh báo 1 phút và giải thích tiếng Việt trước khi khóa. Tại mốc tiêu thụ 180 s, desktop vẫn mở và dịch vụ dừng với lỗi `AttributeError: TimeEnforcer has no attribute remaining` tại `agent/enforcement_worker.py:245`. Kích hoạt lại cảnh báo cấp thêm và ranh giới lịch biểu vẫn còn mở. |
| M3 Đo 1 giờ vật lý | PENDING | Chưa ghi nhận đủ phép đo 45 phút hoạt động, 10 phút nhàn rỗi và 5 phút khóa màn hình. |
| M4 Khởi động lại ngoại tuyến | FAIL | Khởi động lại Windows khi ngoại tuyến bộc lộ lỗi sập khi khởi động dịch vụ. Dịch vụ lưu chỉ số card mạng 12 và Windows trả về chỉ số 13 cho cùng card mạng cùng tên sau khi khởi động lại. Chỉ số cũ tạo ra ảnh chụp PowerShell rỗng mà `agent/dns_settings.py` không phân tích được. Kết nối lại cả hai mạng máy khách vẫn để dịch vụ dừng, và khởi động lại thủ công tái hiện lỗi DNS. Một bước gắn lại chỉ dành cho kiểm thử về sau giúp các hạng mục khác tiếp tục. Xem `observations/m4-offline-reboot-crash.png` và `observations/m4-interface-index-change.png`. |
| M5 Sử dụng hai thiết bị và xóa dữ liệu | PARTIAL | Hai thiết bị x64 đã đăng ký vào cùng một hồ sơ kiểm thử. Thao tác xóa gỡ bỏ ngay hồ sơ cùng các bản ghi hoạt động, bảo mật, chính sách và thông tin xác thực được chọn. Máy A xác nhận biên nhận sau khi khởi động lại dịch vụ thủ công. Máy B ngắt cả hai liên kết tại thời điểm xóa và chuyển từ `pending wipe` sang `applied` sau khi kết nối lại mà không cần khởi động lại dịch vụ. Một lượt tải lên bảo mật muộn trả về 401 và các bảng đã xóa vẫn trống. Hai máy khách được chạy tuần tự để nằm trong giới hạn RAM máy chủ, nên việc trừ hạn mức đồng thời và đối soát ngoại tuyến đồng thời vẫn còn mở. |
| M6 Gỡ cài đặt sạch | PASS | Cả hai máy khách trả về SCM 1060 sau khi gỡ bỏ, cả hai thư mục OGK đều không còn, và các giá trị chính sách DoH của Chrome và Edge không còn. Cả hai máy khách phân giải được tên miền kiểm thử bên ngoài bằng DNS gốc và nhận HTTP 200 qua HTTPS. |

Tệp nén bằng chứng là `ogk-amd64-acceptance-2026-12-26.zip`. Tệp bao gồm đầu ra các bộ kiểm thử
gốc, mã kiểm tra bản dựng và các quan sát thủ công từ lượt chạy này.

Cả hai máy khách cô lập đã được tắt sau khi gỡ bỏ. Máy khách A được khôi phục về `S0-clean`, và máy
ảo `TestMMT` gốc nằm ngoài lượt chạy này.

> **Theo dõi kiểm thử lại Ứng viên phát hành (`feature/setup-onboarding`, `F-P0-05` vẫn OPEN):**
> Các bản sửa nguyên nhân gốc cho các phát hiện Đợt 4 Giai đoạn 2 (cú pháp CMD của
> `CaiDat_MayCon.bat`, lỗi sập hạn mức M2 `TimeEnforcer.remaining()`, lỗi `InterfaceIndex` Windows
> cũ qua khởi động lại ngoại tuyến M4, tranh chấp hủy `wipe-ack` trực tuyến M5, kiểm thử trình duyệt
> Edge/Chrome độc lập và ngưỡng `ClockTamper` đơn điệu đo được) cùng các trình cài đặt đồ họa Inno
> Setup 6 đã được triển khai và kiểm thử nhanh trên máy ảo ARM64 ở nhánh `feature/setup-onboarding`.
> **Không có lỗi nào của Đợt 4 Giai đoạn 2 bên trên được đánh dấu đã giải quyết cho đến khi được xác
> minh lại trên Windows 10/11 AMD64 gốc** theo danh sách bàn giao tái lập được trong
> [docs/onboarding-overhaul.md](./onboarding-overhaul.md).
