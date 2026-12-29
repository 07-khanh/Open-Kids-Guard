# OpenGuard Kids — Kiểm Toán Toàn Diện Trước Phát Hành

> **Ngày kiểm toán ban đầu:** 2026-12-24 · **Commit kiểm toán ban đầu:** `d927092` (`main`)  
> **Cập nhật trạng thái hiện tại:** 2026-12-26 (sau Wave 3 & Wave 4 Stage 1; xem Mục 1A bên dưới)  
> **Tài liệu chuẩn đối chiếu:** [SPEC.md](../SPEC.md), [docs/progress.md](./progress.md), [docs/design.md](./design.md), [PRIVACY.md](../PRIVACY.md), [shared/contracts/README.md](../shared/contracts/README.md)  
> **Chính sách kiểm toán:** Đánh giá dựa trên bằng chứng từ việc kiểm tra trực tiếp mã nguồn sản phẩm thực tế, script đóng gói, tài nguyên thiết kế và thực thi trực tiếp các bộ kiểm thử tự động. Các phát hiện gốc tại commit `d927092` được giữ nguyên vẹn bên dưới; trạng thái khắc phục được theo dõi trực tiếp tại từng mục và trong Mục 1A / Mục 8.

---

## 1A. Trạng Thái Phát Hành Hiện Tại (Sau Wave 3 & Wave 4 Stage 1)

- **Kết luận hiện tại:** **NO-GO — Bản ứng viên phát hành (Release Candidate) đang chờ nghiệm thu trên Windows 10/11 `AMD64` gốc (`F-P0-05` OPEN).**
- **Các hạng mục khắc phục đã hoàn thành (Waves 1–3, `3b9ad85`..`3c17933`, cùng các bản sửa Wave 4 Stage 1 `546fad2`..`8dca802`):**
  - Toàn bộ 4 lỗi mức mã nguồn P0 (`F-P0-01`–`F-P0-04`) và toàn bộ 16 lỗi P1 (`F-P1-01`–`F-P1-16`) đã được xử lý và bao phủ bởi kiểm thử hồi quy tự động (trong đó hành vi thực tế trên Windows của `F-P0-01`, `F-P0-02`, `F-P1-08`, `F-P1-11`, `F-P1-16` và `8dca802` được đưa vào danh sách xác nhận trực tiếp tại `F-P0-05`).
  - 13/14 phát hiện P2 (`F-P2-01`–`F-P2-11`, `F-P2-13`, `F-P2-14`) và 2/6 phát hiện P3 (`F-P3-03`, `F-P3-05`) đã được giải quyết.
- **Các hạng mục không chặn phát hành được chủ động hoãn / để mở (Feature Freeze):**
  - `F-P2-12` (một phần): đã gỡ bỏ `chart.umd.js` và `agent/config.json` không dùng đến; các router/bảng legacy ở backend và đường dẫn kiểm thử extension legacy được giữ lại có chủ đích để bảo toàn `test_api_compatibility.py`.
  - `F-P3-01` (bản đồ trạng thái cục bộ / bộ nhớ đệm hash không giới hạn), `F-P3-02` (các trường hợp biên nhỏ ở agent/backend), `F-P3-04` (tinh chỉnh nhỏ ở frontend/extension) và `F-P3-06` (các tính năng thưởng tùy chọn: thưởng nhiệm vụ F1 và TOTP 2FA F5) vẫn đang mở/hoãn.
- **Điểm chặn phát hành đang mở:** **`F-P0-05`** — Build Windows 10/11 x64 (`AMD64`) gốc, cài đặt/cập nhật/gỡ cài đặt có hướng dẫn, extension/SafeSearch trên Chrome + Edge, bấm giờ vật lý 1 giờ, bộ kiểm thử 7 ngày/100 MiB và Demo Hai Thiết Bị ([docs/windows-amd64-handoff.md](./windows-amd64-handoff.md)). Các lượt chạy sơ bộ Wave 4 Stage 1 trên Windows 11 **ARM64** trong UTM (`546fad2`..`a4b2efd`) được ghi nhận riêng tại [docs/windows-acceptance.md](./windows-acceptance.md) và không đóng `F-P0-05`.

---

## 1. Tóm Tắt Điều Hành Ban Đầu (Bản Chụp Lịch Sử Tại `d927092`, 2026-12-24)

### Kết Luận Mức Độ Sẵn Sàng Phát Hành: **NO-GO (Chưa Sẵn Sàng Phát Hành)**

OpenGuard Kids sở hữu nền tảng mật mã học, giao thức và quyền riêng tư vững chắc: các contract Pydantic chuẩn tắc, chính sách có phiên bản ký Ed25519 chống hạ cấp (anti-rollback), ghim SPKI TLS 1.2+ hỗ trợ xoay khóa gối đầu, xác thực phụ huynh/PIN trẻ em bằng Argon2id có khóa tài khoản bền vững, phiên làm việc bảo vệ CSRF với `HttpOnly`/`Secure`/`SameSite=Lax`, lưu trữ mã hóa AES-GCM/DPAPI, không kiểm tra nội dung / không gửi dữ liệu đo đạc về bên thứ ba, độ bao phủ cột 100% trong `PRIVACY.md` (`110/110` cột `v1_*`), và trình sinh hệ thống thiết kế ngoại tuyến sạch sẽ (`13/13` tài nguyên sinh ra đồng bộ).

Tuy nhiên, việc kiểm tra toàn diện mã nguồn từ đầu đến cuối — bao gồm các commit lớn gần đây về UX, liên kết LAN 2 bước và hệ thống thiết kế (`76fbd30`, `ffcb217`, `d927092`, tổng cộng `+16,600` dòng kể từ lần cập nhật `PROGRESS.md` trước đó) — đã phát hiện **5 P0 (Nghiêm trọng)**, **16 P1 (Cao)**, **14 P2 (Trung bình)** và **6 P3 (Thấp)** phát hiện hợp nhất, **bao gồm cả một kiểm thử tự động đang FAIL trên `HEAD`**:

1. **Leo thang đặc quyền `LocalSystem` trong luồng cài đặt `/kids/` mới (`F-P0-01`):** `OGK-Agent-Windows.zip` thiếu `install-windows.ps1`, và `/kids/` hướng dẫn phụ huynh chạy trực tiếp `OGK-Agent.exe setup` từ thư mục giải nén mà người dùng có quyền ghi (`Downloads\`), đăng ký dịch vụ `OGKAgentService` (`LocalSystem`) mà không sao chép vào `C:\Program Files\OGK-Agent` hay áp dụng NTFS ACL (vi phạm trực tiếp SPEC F5).
2. **Vượt rào chặn ứng dụng theo SHA-256 cực kỳ đơn giản mà không cần quyền quản trị, đồng thời làm sập toàn bộ dịch vụ Windows (`F-P0-02`):** Đổi tên tệp thực thi bị chặn theo SHA-256 thành một tên tệp Windows hợp lệ chứa ký tự nằm ngoài regex của `ProcessName` (ví dụ: `#game.exe` hoặc chữ tiếng Việt như `tròchơi.exe`) sẽ ném ra ngoại lệ `pydantic.ValidationError` không được bắt *trước khi* gọi `process.terminate()`, khiến `OGKAgentService` thoát sạch (SCM không khởi động lại) và khôi phục DNS không lọc.
3. **Lỗi đồng bộ hóa khóa (lock) trong `TimeEnforcer` (`F-P0-03`):** `agent/time_enforcer.py:200` ghi đè `self._lock = threading.RLock()` *trong khi đang giữ `self._lock`* bên trong `_tick_locked()`, vô hiệu hóa hoàn toàn cơ chế loại trừ tương hỗ giữa các luồng (cộng thêm các thao tác thay đổi trạng thái xuyên luồng không có khóa trong `SyncEngine`).
4. **Trang web bất kỳ có thể chiếm quyền điều khiển browser extension (`F-P0-04`):** `connect.js` được chèn vào mọi trang `http(s)://*/child/*` và `worker.js` không bao giờ xác thực `message.origin` với origin máy chủ gia đình đã ghim (đồng thời chấp nhận `http://` thuần trước lần kết nối v1 đầu tiên). Bất kỳ trang độc hại nào tại `https://attacker.tld/child/` đều có thể tắt toàn bộ quy tắc chặn DNR và đánh cắp mọi tên miền đã truy cập mỗi 4 giây (vi phạm SPEC Prohibited #3).
5. **Các cổng nghiệm thu Windows 10/11 x64 (`AMD64`) gốc, Chrome, bấm giờ 1 giờ và Demo Hai Thiết Bị vẫn chưa được xác minh (`F-P0-05`):** Toàn bộ các lượt chạy thực tế đến nay mới chỉ thực hiện trên một máy ảo Windows 11 Home ARM64 trong UTM với trình duyệt Edge.
6. **Các lỗi tác động cao bổ sung (`F-P1-01`–`F-P1-16`):** Thiết bị đã thu hồi có thể được khôi phục lại qua mã ghép nối tạo trước khi thu hồi; `delete_child()` đánh dấu sai lệnh xóa dữ liệu mới là đã hoàn tất nếu trước đó từng chạy xóa thủ công; tranh chấp tắt dịch vụ `wipe_local_data` làm hủy yêu cầu `POST commands/wipe-ack`; khóa ghi SQLite `BEGIN IMMEDIATE` toàn cục bị giữ xuyên suốt quá trình chạy Argon2id, băm tệp ZIP nhiều MB, đọc tệp `doh.txt` từ đĩa trên mỗi pulse và trên 17+ endpoint `GET` chỉ đọc; `test_legacy_safety.py` FAIL trên `HEAD` (lộ lỗi dùng văn phong phụ huynh trong `child_tray.py`); `CaiDat_MayCon.bat` lỗi sau khi nâng quyền UAC và mở trùng trình hướng dẫn cài đặt; `setup_server.py --launch` xung đột với lời nhắc mật khẩu legacy vô điều kiện của `backend/serve.py`; `OGKAgentService` thiếu `SvcShutdown`; `DNSProxy` sập khi gặp `OSError` TCP/UDP và báo lỗi sai với CNAME chứa dấu gạch dưới; ứng dụng khay hệ thống bỏ qua các lượt cộng `+15m` khi hiển thị hạn mức ngày; popup extension làm rơi toàn bộ mốc thời gian; và bộ polling 3 giây trên bảng điều khiển phụ huynh phá hỏng các menu `<details>` đang mở.

**Kết luận cốt lõi:** Kiến trúc tổng thể vững chắc và **không** cần viết lại. Một đợt ổn định tập trung **2–3 ngày** để đóng `F-P0-01`–`F-P0-04` cùng các lỗi P1, tiếp theo là **1–1,5 ngày** kiểm thử nghiệm thu trên Windows 10/11 x64 gốc + Hai Thiết Bị (`F-P0-05`), sẽ đưa OpenGuard Kids đạt trạng thái sẵn sàng phát hành thực sự.

---

## 2. Đánh Giá Kiến Trúc Tổng Thể

### Điểm Mạnh
- **Tính chuẩn mực về giao thức & mật mã học:** Các contract Pydantic v2 đóng và bất biến (`shared/contracts/`) với chuỗi byte ký Ed25519 chuẩn tắc, phiên bản chính sách tăng đơn điệu, TTL ngoại tuyến 7 ngày, ghim SPKI TLS 1.2+ trước khi gửi thông tin xác thực (`secure_transport.py`), và tách biệt khóa ký với khóa mã hóa AES-GCM.
- **Quyền riêng tư & minh bạch ngay từ thiết kế:** Lược đồ `ActivityEvent` F3 đúng 7 trường, tối thiểu hóa tên miền theo PSL, không kiểm tra DOM/nội dung trang/phím gõ/ảnh chụp màn hình, danh sách miễn trừ an toàn bất biến NT6 (`tongdai111.vn`, `moet.gov.vn`, `bocongan.gov.vn`, `school_portals`), và bảng kiểm kê cột cơ sở dữ liệu trong `PRIVACY.md` đầy đủ 100% (`110/110`).
- **Thiết kế cô lập tiến trình & đặc quyền:** Tách biệt chuẩn giữa dịch vụ thực thi chạy quyền `LocalSystem` (`windows_service.py`) và ứng dụng khay hệ thống Win32 chạy trong phiên người dùng không đặc quyền (`child_tray.py`) thông qua ranh giới IPC `127.0.0.1:8765` có xác thực (`loopback.py`) với token bàn giao theo từng phiên và cơ chế dừng ngay khi không hiển thị được biểu tượng.
- **Giao diện web ngoại tuyến không XSS & hệ thống thiết kế:** Không sử dụng `innerHTML` / `eval` trên toàn bộ JS đang hoạt động; `design-system/generate.py` đồng bộ tất cả token, thuật ngữ, SVG và biểu tượng PNG trên cả 4 bề mặt một cách tất định mà không phụ thuộc CDN bên ngoài khi chạy.

### Điểm Yếu Mang Tính Hệ Thống Đã Xác Định
1. **Kỷ luật đồng thời & khóa xuyên ranh giới:** Cả backend (khóa ghi toàn cục SQLite `BEGIN IMMEDIATE` bị giữ qua tác vụ nặng CPU/đĩa và các `GET` chỉ đọc) lẫn agent (gán lại `TimeEnforcer._lock`, chia sẻ trạng thái xuyên luồng không khóa ở `SyncEngine` & `EnforcementWorker`, ghi Tk từ luồng phụ trong `setup_wizard.py`, và race condition tắt dịch vụ của `wipe_local_data`) đều bộc lộ rủi ro đồng thời phát sinh qua các đợt gia cố liên tiếp.
2. **Bất đối xứng trong xử lý lỗi tại các vòng lặp nhạy cảm của agent:** Các ngoại lệ không phải lỗi mạng bị bỏ sót (`pydantic.ValidationError` với tên tệp, `RuntimeError` với `refresh_pending`, `OSError` khi đóng kết nối TCP/UDP DNS, mã `503` khi gửi yêu cầu từ khay hệ thống) thoát khỏi các task worker và làm `OGKAgentService` thoát êm, vô hiệu hóa việc thực thi và khôi phục DNS không lọc.
3. **Tốc độ bổ sung tính năng gần đây vượt quá tốc độ tích hợp & kiểm chứng đầu-cuối:** Các commit `76fbd30` và `d927092` bổ sung `/kids/`, `binding.py`, `setup_wizard.py`, `CaiDat_MayCon.bat`, `parent-views.js`, `child-views.js` và `design-system/`, kéo theo các lỗi hồi quy (`F-P0-01`, `F-P1-07`, `F-P1-08`, `F-P1-09`, `F-P1-13`, `F-P1-14`, `F-P1-15`, `F-P2-01`) và khiến tài liệu tụt hậu đáng kể so với mã nguồn thực tế.
4. **Dấu vết mã legacy chưa được dọn bỏ hoàn toàn:** 16 router backend legacy, 12 module service legacy, 10 bảng legacy, ~550 KB tài nguyên tĩnh không sử dụng (`chart.umd.js`, `dashboard.css`, `dashboard.js`, thư mục `fonts/` chưa import), ~200 dòng giao thức extension legacy và dịch vụ phản hồi khám phá UDP cổng 8889 vô điều kiện vẫn còn nằm trong kho mã và runtime.

---

## 3. Kết Quả Kiểm Thử Tự Động

### Bản Chụp Xác Minh Sau Wave 2 (2026-12-24)
Sau khi hoàn thành **Wave 1** (`F-P0-01`–`F-P0-04`, `F-P1-01`–`F-P1-03`, `F-P1-07`, `F-P1-08`) và **Wave 2** (`F-P1-04`–`F-P1-06`, `F-P1-09`–`F-P1-16`):

| Bộ kiểm thử | Lệnh chạy | Passed | Failed | Skipped | Ghi chú |
| --- | --- | ---: | ---: | ---: | --- |
| Kiểm tra khóa phụ thuộc | `.venv/bin/python -m pip check` | 1 | 0 | 0 | `No broken requirements found.` |
| Kiểm tra đồng bộ hệ thống thiết kế | `.venv/bin/python design-system/generate.py --check` | 1 | 0 | 0 | `Design system assets are up to date (13 files checked).` |
| Bộ Python trong sandbox | `.venv/bin/python -m pytest -v -k "not (<7 loopback/TLS tests>)"` | 445 | 0 | 1* | *1 bỏ qua (`test_update_windows_ps1_parses_with_powershell`, không có `pwsh` trên macOS). 40 cảnh báo deprecation (`F-P3-05`). |
| Nhóm Python loopback/TLS (ngoài sandbox) | `.venv/bin/python -m pytest -v -k "<7 loopback/TLS tests>"` | 7 | 0 | 0 | Toàn bộ 7 kiểm thử socket thật về ghim TLS / DNS UDP+TCP IPv4+IPv6 / xoay pin đều PASS (8 cảnh báo). |
| **Tổng cộng Python trên macOS** | *(453 thu thập)* | **452** | **0** | **1** | **+23 kiểm thử hồi quy Wave 1+2 mới; 0 thất bại.** |
| Kiểm thử đơn vị Node frontend + extension | `node --test frontend-tests/v1.test.cjs browser-extension/tests/v1.test.cjs browser-extension/tests/worker.test.cjs` | 33 | 0 | 0 | Toàn bộ 33 PASS (`287 ms`). |
| Kiểm thử Node trình duyệt Chrome thật (ngoài sandbox) | `node --test frontend-tests/browser_child_login.test.cjs` | 2 | 0 | 0 | Toàn bộ 2 PASS (`3.23 s`), bao phủ ES modules, CSRF/đăng nhập `/child/`, giao diện phụ huynh/trẻ em, huy hiệu lệnh và `0 px` tràn ngang trên dải `360–1440 px`. |
| **Tổng cộng Node trên macOS** | *(35 thu thập)* | **35** | **0** | **0** | **+3 nhóm kiểm thử hồi quy Wave 1+2 mới; 0 thất bại.** |

### Mốc Chuẩn Trước Khắc Phục Ban Đầu (`d927092`)
Thực thi trực tiếp trên `HEAD` (`d927092`) ngày **2026-12-24**, macOS (Darwin), CPython `3.13.7` (`.venv`), `pytest 9.2.0`, Node.js (có Chrome macOS khả dụng ngoài sandbox):

| Bộ kiểm thử | Lệnh chạy | Passed | Failed | Skipped | Ghi chú |
| --- | --- | ---: | ---: | ---: | --- |
| **Mốc Tự Động Sau Wave 3 (2026-12-24, macOS CPython 3.13.7)** | | | | | |
| Kiểm tra khóa phụ thuộc | `.venv/bin/python -m pip check` | 1 | 0 | 0 | `No broken requirements found.` |
| Kiểm tra đồng bộ hệ thống thiết kế | `.venv/bin/python design-system/generate.py --check` | 1 | 0 | 0 | `Design system assets are up to date (13 files checked).` |
| Toàn bộ bộ Python (trong sandbox, trừ 7 test loopback/TLS) | `.venv/bin/python -m pytest -q` | 452 | 0 | 1* | *1 bỏ qua phụ thuộc môi trường (`test_update_windows_ps1_parses_with_powershell`, không có `pwsh` trên macOS). Chỉ còn 2 cảnh báo deprecation từ thư viện bên thứ ba (`passlib`, `starlette.testclient`); toàn bộ 38 cảnh báo `datetime.utcnow()` của SQLAlchemy đã được loại bỏ. |
| Nhóm Python loopback/TLS (ngoài sandbox) | `.venv/bin/python -m pytest <7 loopback/TLS tests> -v` | 7 | 0 | 0 | Toàn bộ 7 kiểm thử socket thật về ghim TLS / DNS UDP+TCP IPv4+IPv6 / xoay pin đều PASS. |
| **Tổng cộng Python trên macOS** | *(460 thu thập)* | **459** | **0** | **1** | **0 thất bại; tăng ròng +31 kiểm thử hồi quy mới so với mốc trước Wave 1.** |
| Kiểm thử đơn vị Node frontend + extension | `node --test frontend-tests/v1.test.cjs browser-extension/tests/v1.test.cjs browser-extension/tests/worker.test.cjs` | 34 | 0 | 0 | Toàn bộ 34 PASS (`327 ms`). |
| Kiểm thử Node trình duyệt Chrome thật (ngoài sandbox) | `node --test frontend-tests/browser_child_login.test.cjs` | 2 | 0 | 0 | PASS ngoài sandbox (`2.94 s`); kiểm tra ES module tĩnh bao phủ toàn bộ 16 module JS của bảng điều khiển. |
| **Tổng cộng Node trên macOS** | *(36 thu thập)* | **36** | **0** | **0** | **0 thất bại; tăng ròng +4 kiểm thử mới so với mốc trước Wave 1.** |

### Ranh Giới Đã Xác Minh vs. Chưa Xác Minh
- **Đã xác minh bằng kiểm thử tự động trên macOS:** Các contract giao thức thuần túy, ký/xác minh Ed25519, Argon2id/khóa tài khoản/CSRF/RBAC, logic lưu trữ/lưu giữ/xóa dữ liệu SQLite, ghim HTTPS+WSS mô phỏng/loopback, logic DNS Proxy UDP/TCP loopback, logic hàng đợi/đối soát ngoại tuyến, kiểm thử đơn vị JS và kiểm tra đăng nhập/bố cục trên Chrome headless macOS.
- **Đã quan sát trên Windows 11 Home ARM64 trong UTM (chỉ mang tính quan sát tương thích, không thay thế ký nghiệm thu x64):** Khởi chạy dịch vụ gói x64 cơ bản, biểu tượng khay/dừng khi mất hiển thị, chặn trang cache C1 trên Edge, chặn ứng dụng C3, bảo toàn bộ đếm khi lùi đồng hồ `-3h`, cô lập DPAPI `LocalSystem` & từ chối ACL đối với tài khoản `child-test` (`docs/windows-acceptance.md`).
- **Chưa xác minh (yêu cầu Windows 10/11 x64 gốc + Chrome/Edge + Hai Thiết Bị):** Build PyInstaller `AMD64` gốc & phân tích AST/thực thi PowerShell cho toàn bộ `packaging/*.ps1`, cài đặt/cập nhật/gỡ cài đặt có hướng dẫn qua `/kids/` & `CaiDat_MayCon.bat`, Secure DNS & SafeSearch trên Chrome + Edge, kiểm tra tên miền công khai `education_20` trả `NOERROR`+answers, bấm giờ vật lý 1 giờ (`≤ ±30 s/hr`), hạn mức 3 phút + tái kích hoạt cảnh báo sau khi cộng giờ, bộ kiểm thử fail-open 7 ngày & hàng đợi 100 MiB, phục hồi sau khởi động lại/ngủ/đăng xuất và Demo Hai Thiết Bị.

---

## 4. Ma Trận Tuân Thủ Yêu Cầu Ban Đầu (Bản Chụp Lịch Sử Tại `d927092`)

> **Ghi chú lịch sử:** Bảng này lưu giữ mốc kiểm toán `d927092` trước khi khắc phục. Để xem trạng thái xử lý sau Wave 3 của mọi lỗi được dẫn chiếu bên dưới (`F-P0-01`–`F-P0-04`, `F-P1-01`–`F-P1-16`, `F-P2-01`–`F-P2-14`, `F-P3-03`, `F-P3-05`), vui lòng xem **Mục 1A**, **Mục 5** và **Mục 8**. `F-P0-05` (nghiệm thu Windows 10/11 `AMD64` gốc) vẫn đang **OPEN**.

Chú giải trạng thái: `Verified (Automated)` (Đã xác minh tự động) · `Implemented — Windows x64 Verification Pending` (Đã triển khai — chờ xác minh Windows x64) · `Partially Compliant / Defect Found` (Tuân thủ một phần / phát hiện lỗi) · `Intentionally Deferred (Optional)` (Chủ động hoãn — tùy chọn).

| Mã YC | Tóm tắt yêu cầu (`SPEC.md`) | Vị trí triển khai | Kiểm thử tự động | Kiểm thử nghiệm thu thủ công | Trạng thái hiện tại | Khoảng trống / điểm chưa chắc chắn còn lại |
| --- | --- | --- | --- | --- | --- | --- |
| **NT1** | Biểu tượng khay luôn hiển thị & thông báo khởi động; dừng nếu không thể hiển thị biểu tượng | `agent/child_tray.py`, `agent/windows_service.py`, `agent/service_runtime.py`, `agent/loopback.py` | `test_agent_service.py`, `test_agent_enforcement.py`, `test_legacy_safety.py` | `docs/windows-acceptance.md` (W1, W4, M7) | **Partially Compliant / Defect Found** | `setup_wizard.py:320` thiếu `sc.exe failureflag OGKAgentService 0` (`F-P0-01`); `QueuePressure` 503 làm đói heartbeat (`F-P1-12`); các kiểm tra Explorer/overflow/ẩn biểu tượng trên x64 gốc đang chờ (`F-P0-05`). |
| **NT2 & Prohibited 1–4** | Tối thiểu hóa dữ liệu (chỉ siêu dữ liệu); không kiểm tra nội dung, không chạy ẩn, không gửi telemetry bên thứ ba | `shared/contracts/events.py`, `agent/domain_filter.py`, `browser-extension/pulse.js`, `PRIVACY.md` | `test_contracts.py`, `test_legacy_safety.py`, `browser-extension/tests/worker.test.cjs` | Bắt gói tin/nhật ký trên x64 gốc (W2) | **Partially Compliant / Defect Found** | Lõi agent/backend tuân thủ; **TUY NHIÊN** lỗi chiếm quyền origin ở extension (`F-P0-04`) cho phép trang độc hại đánh cắp lịch sử duyệt web; `/events/batch` chưa ép tối thiểu hóa PSL phía máy chủ (`F-P2-04`); dịch vụ khám phá UDP cổng 8889 legacy vẫn phát tên máy (`F-P2-09`). |
| **NT3** | Tiếng nói của trẻ (`Xin thêm giờ`, `Con nghĩ trang này bị chặn nhầm`) được ghi nhận kèm phản hồi của phụ huynh | `agent/child_tray.py`, `child-app/{index.html,v1.js,request-submit.js}`, `browser-extension/blocked.js`, `backend/app/routers/core.py` | `test_v1_dashboards.py`, `test_agent_service.py`, `frontend-tests/v1.test.cjs` | Luồng gửi yêu cầu thực tế trên Chrome/Edge + khay hệ thống (W1, W2) | **Partially Compliant / Defect Found** | Liên kết khiếu nại từ `blocked.html` làm rơi `device_id` (`F-P1-14`); `child_tray.py:51` dùng nhãn của phụ huynh `Đã duyệt` thay vì câu chữ cho trẻ `Bố mẹ đã đồng ý` (`F-P1-07`); `QueuePressure` 503 làm sập khay khi gửi yêu cầu (`F-P1-12`). |
| **NT4** | Giải thích rõ khi chặn (lý do + người đặt quy tắc, không lỗi mạng giả/im lặng) | `agent/notice_manager.py`, `agent/app_enforcer.py`, `agent/dns_proxy.py`, `browser-extension/{blocked.js,notices.js}` | `test_agent_enforcement.py`, `test_dns_proxy.py`, `test_companion_ui.py` | Demo trực tiếp chặn app/DNS/khóa máy/extension (W2, W4) | **Partially Compliant / Defect Found** | Popup extension làm rơi toàn bộ mốc thời gian và gán sai nhãn ứng dụng bị chặn (`F-P1-14`); `policy_eval.js` lộ thuật ngữ `NT6`/`DNS-over-HTTPS` (`F-P2-11`); `F-P0-02` làm hỏng thông báo chặn ứng dụng với tên tệp phi-ASCII/ký tự đặc biệt. |
| **NT5** | Minh bạch hai chiều: trẻ thấy cùng báo cáo + nhật ký kiểm toán thay đổi quy tắc của phụ huynh | `backend/app/services/core_reports.py`, `backend/app/assets/v1-reports.js`, `child-app/`, `agent/child_tray.py` | `test_v1_dashboards.py`, `test_server_core.py`, `frontend-tests/v1.test.cjs` | Đối chiếu trực tiếp phụ huynh/trẻ em trên x64 (W2, W5) | **Partially Compliant / Defect Found** | `child-views.js` hiển thị đủ hạn mức ngày & vòng tròn 85% khi thiếu dữ liệu đo đạc (`F-P1-13`); `core_reports.py` bỏ qua `policy.timezone` (`F-P1-06`); `v1_collection_health` trả 403 cho `child-view` dù `PRIVACY.md` ghi khác (`F-P2-14`). |
| **NT6** | Miễn trừ an toàn vĩnh viễn (`tongdai111.vn`, cổng trường học, cuộc gọi khẩn cấp của HĐH) | `agent/domain_filter.py`, `agent/app_enforcer.py`, `shared/contracts/policy.py` | `test_dns_proxy.py`, `test_agent_enforcement.py`, `test_legacy_safety.py` | Kiểm tra `tongdai111.vn` trả `NOERROR`+answers & khóa máy trên x64 gốc (W2, W3) | **Implemented — Windows x64 Verification Pending** | Chờ giảng viên xác nhận cách hiểu (`AGENTS.md` #26): khóa màn hình Windows gốc vẫn giữ cuộc gọi khẩn cấp của HĐH nhưng chặn truy cập trình duyệt trên cùng thiết bị tới `tongdai111.vn`/trang trường học trong lúc bị khóa. |
| **F1.1** | Hạn mức ngày (ngày thường & cuối tuần), kiểm thử khóa 3 phút | `agent/time_enforcer.py`, `backend/app/services/core.py` | `test_agent_enforcement.py`, `test_server_core.py` | Khóa 3 phút & Demo Hai Thiết Bị trên x64 gốc (W3, W5) | **Partially Compliant / Defect Found** | `TimeEnforcer._lock` bị ghi đè mỗi nhịp (`F-P0-03`); ứng dụng khay bỏ qua các lượt cộng `+15m` (`F-P1-13`); kiểm thử 3 phút & hai thiết bị trên x64 gốc đang chờ (`F-P0-05`). |
| **F1.2** | Lịch tuần 7×48 khung 30 phút, khóa ≤5 s ngoài khung cho phép | `shared/contracts/policy.py`, `agent/time_enforcer.py`, `parent-app/policy-editor.js` | `test_agent_enforcement.py`, `test_contracts.py`, `frontend-tests/v1.test.cjs` | Bấm giờ mốc biên ≤5 s trên x64 gốc (W3) | **Implemented — Windows x64 Verification Pending** | Thời gian trễ trước khi khóa không kiểm tra lại `schedule_exception` (`F-P2-06`); bấm giờ x64 gốc đang chờ (`F-P0-05`). |
| **F1.3** | Tính giờ chỉ khi đang hoạt động (trừ lúc khóa & rảnh >5 phút), sai số ≤ ±30 s/hr | `agent/time_enforcer.py`, `agent/enforcement_worker.py`, `agent/browser_timing.py` | `test_agent_enforcement.py`, `test_offline_timing.py` | Bấm giờ vật lý 1 giờ trên x64 (W3) | **Partially Compliant / Defect Found** | Lỗi `TimeEnforcer._lock` (`F-P0-03`); `_time_loop`/`flush()` chưa đồng bộ (`F-P2-06`); thiếu `SvcShutdown` làm rơi tới 60 s khi tắt máy (`F-P1-11`); chưa chạy bấm giờ 1 giờ (`F-P0-05`). |
| **F1.4** | Cảnh báo ở mốc 10, 5, 1 phút; 60 s ân hạn lưu bài | `agent/time_enforcer.py` | `test_agent_enforcement.py` | Kiểm thử 3 phút + tái kích hoạt sau `+15m` trên x64 gốc (W3) | **Implemented — Windows x64 Verification Pending** | Chờ giảng viên xác nhận (`AGENTS.md` #24) rằng 60 s cuối của hạn mức là thời gian ân hạn lưu bài (không cộng thêm +60 s). Chờ kiểm thử x64 gốc. |
| **F1.5** | Chống lùi đồng hồ (-3 h: không tăng hạn mức, ghi nhận sự kiện) | `agent/time_enforcer.py`, `agent/trusted_clock.py`, `agent/sync_engine.py` | `test_agent_enforcement.py`, `test_offline_timing.py` | `run-windows-block2.ps1 -Stage ClockTamper` (W3) | **Partially Compliant / Defect Found** | Logic đã xác minh trong pytest, nhưng `run-windows-block2.ps1` chưa kiểm chứng sự kiện `clock_rollback` được phát ra (`F-P2-13`), và khởi động lại khi ngoại tuyến kích hoạt fail-open ngay lập tức (`F-P1-16`). |
| **F1.6** | *(Khuyến nghị)* Hạn mức thời gian theo nhóm ứng dụng | `shared/contracts/policy.py`, `agent/app_enforcer.py`, `parent-app/policy-editor.js` | `test_agent_enforcement.py`, `test_contracts.py`, `frontend-tests/v1.test.cjs` | Kiểm thử đổi tên nhiều lần & nhóm ứng dụng trên x64 gốc (W4) | **Implemented — Windows x64 Verification Pending** | Các dòng nhóm ứng dụng trùng lặp thiếu kiểm tra hợp lệ ở client (`F-P1-15`); chờ xác minh trên x64 gốc (`F-P0-05`). |
| **F1.7** | *(Tùy chọn)* Thưởng thêm giờ khi hoàn thành nhiệm vụ | Chưa triển khai | — | — | **Intentionally Deferred (Optional)** | Hoãn theo `AGENTS.md` dòng 66 (`F-P3-06`). |
| **F2.1** | Cho phép/chặn ứng dụng theo tên + SHA-256 (đổi tên `notepad.exe` → `game.exe`) | `agent/app_enforcer.py` | `test_agent_enforcement.py` | `run-windows-block2.ps1 -Stage AppBlock` (W4) | **Partially Compliant / Defect Found** | **Lỗi P0 vượt chặn + sập dịch vụ** khi tệp đổi tên chứa ký tự ngoài regex của `ProcessName` (`F-P0-02`). Chờ kiểm thử x64 gốc. |
| **F2.2** | Dừng tiến trình bị chặn & hiển thị giải thích (không im lặng) | `agent/app_enforcer.py`, `agent/notice_manager.py` | `test_agent_enforcement.py`, `test_companion_ui.py` | Tài khoản trẻ em chuẩn trên x64 gốc (W4) | **Partially Compliant / Defect Found** | Cùng lỗi `F-P0-02` xảy ra trước khi dừng tiến trình; bão popup `AccessDenied` không tiết lưu trên tiến trình được bảo vệ (`F-P2-07`). |
| **F2.3** | DNS Proxy cục bộ `127.0.0.1:53`, chặn tên miền con, ≥95% trên 50 miền, 0% dương tính giả trên 20 miền giáo dục | `agent/dns_proxy.py`, `agent/domain_filter.py`, `agent/dns_settings.py` | `test_dns_proxy.py` (50/50 & 0/20 mô phỏng) | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Partially Compliant / Defect Found** | `OSError` socket TCP/UDP không được bắt làm sập proxy; CNAME chứa dấu gạch dưới gây `SERVFAIL` giả (`F-P1-10`); gỡ cài đặt không sạch có thể để lại DNS hỏng (`F-P2-09`); kiểm thử trực tiếp x64 + Chrome/Edge đang chờ (`F-P0-05`). |
| **F2.4** | Phân loại 6 nhóm (≥200 mục) + mặc định tuổi 6–11; chỉ dùng tập miền kiểm thử an toàn | `agent/dns_data/{categories.csv,corpus.json,doh.txt}`, `agent/domain_filter.py` | `test_dns_proxy.py` (421 mục; nhóm không phù hợp lứa tuổi chỉ dùng `.example`) | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Implemented — Windows x64 Verification Pending** | 421 mục tuyển chọn đã xác minh; phân giải DNS thực tế trên x64 đang chờ (`F-P0-05`). |
| **F2.5** | Ép buộc SafeSearch qua DNS (`nslookup` + trình duyệt) | `agent/dns_proxy.py`, `shared/contracts/policy.py` | `test_dns_proxy.py` (gồm `AAAA` NODATA) | `nslookup` + duyệt web trực tiếp trên Chrome/Edge (W2) | **Implemented — Windows x64 Verification Pending** | Kiểm tra SafeSearch & chính sách DoH trên Chrome/Edge x64 gốc đang chờ (`F-P0-05`). |
| **F3.1** | Lược đồ sự kiện F3 đúng 7 trường & 9 loại sự kiện | `shared/contracts/events.py`, `agent/enforcement_worker.py`, `agent/dns_proxy.py` | `test_contracts.py`, `test_agent_enforcement.py`, `test_dns_proxy.py` | Kiểm tra lưu lượng sự kiện thực tế trên x64 gốc (W3) | **Partially Compliant / Defect Found** | Lược đồ đóng & được thực thi, nhưng `/events/batch` thiếu giới hạn mốc thời gian/thời lượng và ép PSL phía máy chủ (`F-P2-04`). |
| **F3.2** | Biểu đồ ngày/tuần cho phụ huynh, top 10 ứng dụng/miền, lượt chặn, yêu cầu | `backend/app/services/core_reports.py`, `parent-app/`, `v1-reports.js` | `test_v1_dashboards.py`, `frontend-tests/v1.test.cjs` | Kiểm tra trực tiếp Chrome/Edge + di động (W2) | **Partially Compliant / Defect Found** | Bộ lọc ngày báo cáo gây lỗi 422 trên nhiều tab (`F-P1-15`); lệch múi giờ (`F-P1-06`); danh sách yêu cầu sắp xếp theo UUIDv4 (`F-P2-04`). |
| **F3.3** | Giao diện thân thiện `'Hôm nay em đã dùng gì'` cho trẻ | `child-app/`, `agent/child_tray.py` | `test_v1_dashboards.py`, `test_companion_ui.py`, `browser_child_login.test.cjs` | Kiểm tra trực tiếp Chrome/Edge + khay Windows (W1, W2) | **Partially Compliant / Defect Found** | Vòng tròn trung tâm hiển thị đủ hạn mức khi thiếu dữ liệu đo đạc hôm nay (`F-P1-13`); khay hệ thống hiện câu chữ trạng thái kiểu phụ huynh (`F-P1-07`). |
| **F3.4** | Tự động lưu giữ 90 ngày + xóa đồng thời trẻ trên máy chủ & agent | `backend/app/services/{retention.py,lifecycle.py}`, `agent/sync_engine.py`, `agent/local_cache.py` | `test_lifecycle.py` | Xóa đồng thời hai thiết bị online+offline (W5) | **Partially Compliant / Defect Found** | `delete_child()` đánh dấu sai lệnh xóa mới là đã xong sau một lần xóa thủ công trước đó (`F-P1-02`); race condition tắt agent làm hủy `wipe-ack` (`F-P1-03`); tệp `bootstrap.json` còn sót sau khi xóa (`F-P2-09`). |
| **F3.5** | Bảng trường dữ liệu `PRIVACY.md` chính xác (mục đích, thời hạn, quyền truy cập) | `PRIVACY.md` | Xác minh tự động bằng script (`110/110` cột `v1_*`) | Rà soát tài liệu | **Verified (Automated)** *(thiếu sót tài liệu nhỏ)* | Toàn bộ `110/110` cột SQL khớp. Thiếu sót nhỏ: `/kids/`, `/server/binding-info`, UDP 8889 và quyền truy cập `child-view` của `v1_collection_health` (`F-P2-14`). |
| **F4.1** | `1 parent : n children : m devices` + ghép nối mã 8 ký tự 10 phút | `backend/app/core_models.py`, `services/core.py`, `agent/enroll.py` | `test_server_core.py`, `test_agent_provisioning.py` | Demo Hai Thiết Bị (W5) | **Partially Compliant / Defect Found** | Thiết bị đã thu hồi có thể bị khôi phục lại bằng mã ghép nối trước khi thu hồi (`F-P1-01`); `allow_domain`/`allow_app` có thể áp nhầm thiết bị (`F-P2-10`). |
| **F4.2** | Chính sách hiệu lực ≤60 s; lệnh khẩn ≤5 s qua WebSocket | `backend/app/services/commands.py`, `routers/core.py`, `agent/sync_engine.py` | `test_agent_service.py`, `test_server_core.py` | Đo bấm giờ trên x64 gốc (W3, W5) | **Partially Compliant / Defect Found** | Đã có đẩy WSS & dự phòng 45 s, nhưng tranh chấp khóa `BEGIN IMMEDIATE` (`F-P1-04`) và vòng lặp WSS 1 s không làm mới token (`F-P2-06`) đe dọa SLA khi có tải; độ trễ 3 s của `manual_lock` chỉ còn dư <2 s (`F-P3-02`); chờ bấm giờ x64. |
| **F4.3** | Chính sách có phiên bản, xác minh toàn vẹn (từ chối giả mạo & hạ cấp) | `shared/contracts/policy.py`, `backend/app/crypto.py`, `agent/sync_engine.py` | `test_contracts.py`, `test_trust_rotation.py`, `test_server_core.py` | Xoay khóa trực tiếp trên x64 (W1) | **Verified (Automated)** *(lỗi khi xoay khóa)* | Xác minh Ed25519 cốt lõi vững chắc; xoay khóa ký làm hỏng `dashboard.review()` (`F-P2-05`). |
| **F4.4** | Nhật ký kiểm toán đầy đủ (ai, khi nào, IP, cũ/mới) hiển thị cho trẻ | `backend/app/services/{core.py,lifecycle.py}`, `routers/core.py`, `v1-reports.js` | `test_server_core.py`, `test_lifecycle.py` | Đối chiếu nhật ký phụ huynh/trẻ em trực tiếp (W2) | **Verified (Automated)** *(thiếu sót nhỏ)* | Các thay đổi lõi + bản ghi `data_deleted` không PII đã được kiểm toán; thu hồi do tái sử dụng refresh token & đặt lại mật khẩu qua CLI cho admin/phụ huynh chưa có con chưa được kiểm toán (`F-P2-03`). |
| **F4.5** | Lưu đệm ngoại tuyến, đồng bộ lô lũy đẳng, hết hạn fail-open có tài liệu hóa | `agent/local_cache.py`, `agent/sync_engine.py`, `agent/trusted_clock.py` | `test_offline_timing.py`, `test_agent_service.py` | Kiểm thử 7 ngày, 100 MiB, Demo Hai Thiết Bị trên x64 gốc (W4, W5) | **Partially Compliant / Defect Found** | Khởi động lại khi ngoại tuyến lập tức fail-open (`F-P1-16`); biên nhận `conflict` gây nghẽn đầu hàng đợi outbox (`F-P1-12`); `refresh_pending` làm sập dịch vụ khi ngoại tuyến (`F-P1-11`); chờ chạy bộ kiểm thử x64 (`F-P0-05`). |
| **F5.1** | Argon2id (≥10 ký tự), khóa 5 lần sai/15 phút, giới hạn IP; *(TOTP tùy chọn)* | `backend/app/services/{core_auth.py,children.py}`, `routers/core.py` | `test_server_core.py`, `test_pin_extension.py` | Kiểm tra khóa tài khoản trực tiếp trên trình duyệt | **Partially Compliant / Defect Found** | Argon2id/khóa tài khoản chắc chắn, nhưng có lỗi lộ tên tài khoản `child-view` không giới hạn tốc độ (`F-P2-03`) và giữ `BEGIN IMMEDIATE` trong lúc chạy Argon2id (`F-P1-04`). TOTP tùy chọn được hoãn (`F-P3-06`). |
| **F5.2** | Phiên 12 giờ, `HttpOnly`/`Secure`/`SameSite=Lax`, đăng xuất phía máy chủ, CSRF | `backend/app/services/core_auth.py`, `routers/core.py`, `v1-api.js` | `test_server_core.py`, `test_v1_dashboards.py`, `browser_child_login.test.cjs` | Chrome + Edge trên x64 (W2) | **Partially Compliant / Defect Found** | Thực thi phía máy chủ chắc chắn; `logout()` khi hết phiên khiến người dùng kẹt trong giao diện và nút đăng xuất `v1-auth.html` báo 403 trước khi xác thực lại (`F-P1-15`); thiếu tiêu đề CSP/X-Frame-Options (`F-P2-02`). |
| **F5.3** | TLS 1.2+ & ghim chứng chỉ/SPKI của agent | `backend/serve.py`, `agent/secure_transport.py`, `agent/trust.py` | `test_trust_rotation.py`, `test_agent_provisioning.py`, `test_agent_service.py` | Tin cậy CA + xoay khóa trên x64 (W1) | **Verified (Automated)** *(chờ x64)* | Đã xác minh từ chối TLS 1.1 & ghim SPKI trước thông tin xác thực; đổi IP DHCP trên `setup_server.py` gây lệch SAN (`F-P1-09`). |
| **F5.4** | Access token 15 phút + refresh token xoay vòng, gắn thiết bị, thu hồi | `backend/app/services/core_auth.py`, `routers/core.py` | `test_server_core.py` | Xoay vòng token qua lần kết nối lại (W3) | **Partially Compliant / Defect Found** | Thiết bị đã thu hồi có thể khôi phục qua mã ghép nối cũ (`F-P1-01`); bảng `v1_device_tokens` phình to không giới hạn (`F-P1-05`). |
| **F5.5** | AES-GCM cho trường nhạy cảm; khóa env/DPAPI; bí mật được băm | `backend/app/crypto.py`, `agent/local_cache.py`, `agent/platform_adapters.py` | `test_server_core.py`, `test_agent_service.py` | Kiểm tra DPAPI `LocalSystem` trên x64 gốc (W1) | **Implemented — Windows x64 Verification Pending** | Đã xác minh trên macOS + máy ảo ARM64; chờ kiểm tra DPAPI & kế thừa ACL trên x64 gốc (`F-P0-05`). |
| **F5.6** | 3 vai trò (`parent`, `child-view`, `admin`) + kiểm tra IDOR ở cấp truy vấn | `backend/app/services/core_auth.py`, `routers/core.py` | `test_server_core.py`, `test_v1_dashboards.py`, `test_lifecycle.py` | Rà soát API/vai trò | **Verified (Automated)** | Quyền sở hữu cấp truy vấn được thực thi; cần bổ sung kiểm thử chéo phụ huynh tường minh cho `/devices/{id}/pairing` & `DELETE /devices/{id}` (`F-P2-14`). |
| **F5.7** | Tài khoản trẻ em không phải Admin; ACL thư mục cài đặt/cấu hình agent chỉ SYSTEM+Admin | `packaging/install-windows.ps1`, `agent/platform_adapters.py`, `agent/setup_wizard.py` | `test_guided_onboarding.py` | `run-windows-block2.ps1 -Stage Acls` (W1) | **Partially Compliant / Defect Found (P0)** | **`/kids/` + `OGK-Agent.exe setup` cài dịch vụ `LocalSystem` từ thư mục người dùng có quyền ghi mà không có NTFS ACL (`F-P0-01`)!** |
| **F5.8** | Không chế độ ẩn/lén lút; dừng nếu không hiển thị được biểu tượng; tài liệu sử dụng hợp pháp | `agent/service_runtime.py`, `agent/windows_service.py`, `docs/lifecycle-and-release.md` | `test_agent_enforcement.py`, `test_agent_service.py`, `test_legacy_safety.py` | Kiểm thử dừng mất hiển thị M7 trên x64 gốc (W4) | **Implemented — Windows x64 Verification Pending** | Đã xác minh việc dừng sử dụng các stub anti-tamper cũ; `setup_wizard.py` cần thêm `sc.exe failureflag OGKAgentService 0` (`F-P0-01`). |
| **SPEC §2.2** | Ghi chú framework dashboard (Jinja2+HTMX hoặc React nhẹ; dùng được trên di động) | `parent-app/`, `child-app/`, `backend/app/assets/v1.css` | `browser_child_login.test.cjs` (`375–1920 px`, `0 px` tràn ngang) | Kiểm tra trên trình duyệt di động + máy tính | **Open Interpretation** | Dùng HTML/JS ES-module thuần (`AGENTS.md` #3); vẫn chờ xác nhận của người chấm. |
| **Appendix** | Tập 60 tên miền kiểm thử (20 giáo dục, 10 giải trí, 8 MXH, 7 game, 5 DoH, 10 mô phỏng an toàn) | `agent/dns_data/{corpus.json,generate_corpus.py,categories.csv}` | `test_dns_proxy.py` | `run-windows-acceptance.ps1 -Stage DNS` (W2) | **Implemented — Windows x64 Verification Pending** | Đã xác minh đúng số lượng & các tên miền công khai an toàn thực tế; chờ chạy DNS trực tiếp trên x64 (`F-P0-05`). |

---

## 5. Các Lỗi Đã Xác Nhận

Toàn bộ các phát hiện dưới đây đều ở trạng thái **Confirmed** qua kiểm tra mã nguồn trực tiếp và/hoặc thực thi thực tế. Các lỗi liên quan đã được gộp nhóm để tránh trùng lặp.

---

### P0 — Nghiêm Trọng (Bảo Mật, Mất Dữ Liệu hoặc Vi Phạm Yêu Cầu Bắt Buộc)

#### `F-P0-01` — **[RESOLVED trong Wave 1 — Chờ Thực Thi Windows x64 Gốc tại `F-P0-05`]** `/kids/` + `OGK-Agent.exe setup` Cài Đặt Dịch Vụ `LocalSystem` Từ Thư Mục Người Dùng Có Quyền Ghi
- **Mức độ:** `P0` · **Trạng thái:** **Đã giải quyết ở mã nguồn & kiểm thử tự động (2026-12-24); Chờ xác minh trên Windows x64 gốc (`F-P0-05`)**
- **Cách khắc phục:**
  1. `agent/setup_wizard.py`: bổ sung `is_protected_install_location()` để `install_and_start_windows_service()` từ chối an toàn (`PermissionError`) nếu `exe_path` nằm ngoài `%ProgramFiles%\OGK-Agent`; áp dụng lại `icacls.exe` (`SYSTEM:(OI)(CI)F`, `Administrators:(OI)(CI)F`, `Users:(OI)(CI)RX`), sửa cú pháp `sc.exe failure` actions (`restart/5000/restart/15000//0`), chạy `sc.exe failureflag OGKAgentService 0` (`check=True`), áp dụng `WindowsProtectedFiles` + giới hạn dung lượng đọc trong `extract_public_trust_zip()`, và chụp giá trị tất cả biến Tk trên luồng GUI chính trước khi khởi chạy `worker()`.
  2. `agent/enroll.py` & `agent/trust.py`: thêm `_persist_ca_certificate()` để cả lần ghép nối ban đầu lẫn xoay chứng chỉ CA đều sao chép `cert.pem` vào `data_dir/trust/ca.pem` (có ACL bảo vệ), tránh hỏng dịch vụ khi khởi động lại sau khi dọn USB/Downloads.
  3. `packaging/build-windows.ps1` & `backend/app/kids_app.py`: đóng gói kèm `CaiDat_MayCon.bat` và `install-windows.ps1` bên trong `OGK-Agent-Windows.zip` và cập nhật Bước 3 của `/kids/` hướng dẫn chạy `CaiDat_MayCon.bat` (cài đặt vào vùng được bảo vệ `C:\Program Files\OGK-Agent`).
  4. Đã xác minh qua `test_setup_wizard_refuses_unprotected_service_install_sets_safe_scm_recovery_and_persists_ca_file` và `test_kids_package_and_caidat_launcher_enforce_protected_install_and_single_wizard` (`73/73` kiểm thử onboarding/binding/provisioning/safety/trust đều PASS). Thực thi trên Windows x64 gốc thuộc phạm vi `F-P0-05`.

#### `F-P0-02` — **[RESOLVED trong Wave 1]** Trẻ Không Cần Quyền Quản Trị Có Thể Vượt Rào Chặn Ứng Dụng SHA-256 và Làm Sập Vĩnh Viễn `OGKAgentService` Qua Ký Tự Trong Tên Tệp `.exe`
- **Mức độ:** `P0` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Bổ sung `canonical_process_subject()` trong `agent/app_enforcer.py` (ưu tiên `ProcessName` hợp lệ, dự phòng về `rule.process_name` đã đăng ký khi khớp SHA-256, sau đó chuẩn hóa ASCII nghiêm ngặt / `"unknown-app.exe"`), áp dụng trong `AppEnforcer.decision()`, `AppEnforcer.scan()`, và `EnforcementWorker.{event,_emit_interval}` để tên tệp sai định dạng/Unicode/quá dài không bao giờ ném `ValidationError` hay bỏ qua `process.terminate()`. Đồng thời đóng lỗ hổng vượt hạn mức theo ứng dụng liên quan bằng cách giữ lại `fg_pid` trong `agent/child_tray.py:774-779` ngay cả khi xác thực `ProcessName` thất bại và tra cứu SHA-256 đã đăng ký theo PID trong `AppEnforcer.resolve_digest()` / `EnforcementWorker.step()`. Đã thêm 2 kiểm thử hồi quy trong `backend/tests/test_agent_enforcement.py` (`test_renamed_blocked_executable_with_special_or_unicode_chars_still_terminates_without_crashing` và `test_per_app_budget_cannot_be_bypassed_by_special_char_filename_via_foreground_pid`). Đã xác minh: `51/51` kiểm thử trong `test_agent_enforcement.py` PASS. *(Kiểm chứng thực tế với tài khoản chuẩn trên Windows gốc thuộc `F-P0-05`.)*

#### `F-P0-03` — **[RESOLVED trong Wave 1]** `TimeEnforcer` Ghi Đè `RLock` Đang Giữ Trên Mỗi Nhịp + Thay Đổi Trạng Thái Xuyên Luồng Không Khóa Trong `SyncEngine`
- **Mức độ:** `P0` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Xóa lệnh gán lại sai lầm `self._lock = threading.RLock()` tại `agent/time_enforcer.py:200`; bổ sung các phương thức an toàn luồng `locked()`, `update_policy()`, `save()` và `reconcile_server_state()` nguyên tử trên `TimeEnforcer`; và định tuyến mọi thao tác truy cập chính sách/trạng thái/lưu trữ xuyên luồng trong `agent/sync_engine.py`, `agent/enforcement_worker.py` và `agent/service_runtime.py` đi qua `TimeEnforcer._lock`. Đã thêm kiểm thử hồi quy `test_time_enforcer_lock_remains_stable_and_serializes_concurrent_access` trong `backend/tests/test_agent_enforcement.py`. Đã xác minh: `111/111` kiểm thử PASS trên `test_agent_enforcement.py`, `test_offline_timing.py` và `test_agent_service.py` (không tính 1 kiểm thử TLS loopback chạy ngoài sandbox).

#### `F-P0-04` — **[RESOLVED trong Wave 1]** Trang Web Bất Kỳ Có Thể Chiếm Quyền Origin Của Browser Extension, Tắt Chặn Trình Duyệt và Đánh Cắp Lịch Sử Duyệt Web
- **Mức độ:** `P0` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `browser-extension/worker.js`: bổ sung `getManagedTrustedOrigin()`, `resolveTrustedV1Origin()`, `isAllowedHouseholdOrigin()` và `isLoopbackHostname()`. Lần ghép nối v1 đầu tiên chỉ chấp nhận các origin HTTPS thuộc mạng LAN nội bộ/loopback/miền cục bộ dành riêng (hoặc `chrome.storage.managed.serverOrigin` bất biến được cấu hình tường minh), xác minh có `device_id` khác rỗng từ `/api/v1/extension/status` trước khi xóa quy tắc DNR, và ghim `trustedOrigin` vào `chrome.storage.local`. Mọi lệnh `connect` tiếp theo từ origin khác đều bị từ chối an toàn trước khi thực hiện I/O mạng hay thay đổi DNR.
  2. Giới hạn đường dẫn kết nối legacy trước v1 chỉ cho máy chủ loopback (`127.0.0.1`/`localhost`/`::1`) khi chưa có origin v1/đã ghim; giới hạn `reattachChildBridgeTab()` chỉ gắn lại trên origin đã ghim/gia đình; bổ sung thao tác `reset-trusted-origin` chỉ dùng được từ `notices.html` (bị chặn khi có chính sách quản trị).
  3. `browser-extension/connect.js`: bổ sung lớp phòng thủ sâu `isAllowedBridgePage()` từ chối chuyển tiếp `mmt-web-connect` từ các trang `http://` không phải loopback.
  4. Đã thêm kiểm thử chống chiếm quyền toàn diện trong `browser-extension/tests/v1.test.cjs` (`F-P0-04: extension rejects untrusted public/HTTP origins and blocks cross-origin hijacking`). Đã xác minh: `31/31` kiểm thử Node extension/frontend PASS. *(Xác minh trực tiếp trên Chrome/Edge thuộc `F-P0-05`.)*

#### `F-P0-05` — Các Cổng Nghiệm Thu Windows 10/11 x64 (`AMD64`) Gốc, Chrome, Bấm Giờ 1 Giờ và Hai Thiết Bị Vẫn Chưa Được Xác Minh
- **Mức độ:** `P0` · **Trạng thái:** Confirmed
- **Thành phần & Vị trí:** `docs/windows-acceptance.md:45-290, 484-510`, `PROGRESS.md:77-87`
- **Mô tả:** Toàn bộ quá trình kiểm thử Windows thực tế đến nay chỉ diễn ra trên một máy ảo Windows 11 Home **ARM64** trong UTM và chỉ dùng trình duyệt Edge. Mọi mục trong bảng kiểm Windows 10/11 **x64 (`AMD64`)** gốc vẫn chưa được đánh dấu (`[ ]`): build PyInstaller x64 gốc, cài đặt/cập nhật/gỡ cài đặt có hướng dẫn, cô lập DPAPI/ACL `LocalSystem`, Secure DNS & SafeSearch trên Chrome + Edge, kiểm tra `education_20` công khai trả `NOERROR`+answers, bấm giờ chính xác 1 giờ (`≤ ±30 s/hr`), bộ kiểm thử fail-open 7 ngày & hàng đợi 100 MiB, và Demo Thủ Công Hai Thiết Bị.
- **Tác động:** Các tiêu chí nghiệm thu phát hành trong `SPEC.md` (Nền tảng: Windows 10/11 x64, F1–F5) và `AGENTS.md` (#35, Milestones 3–14) không thể ký xác nhận trung thực nếu thiếu bằng chứng trên x64 gốc.
- **Khuyến nghị khắc phục:** Thực thi đầy đủ quy trình nghiệm thu Windows 10/11 x64 gốc (Mục 9 bên dưới) *sau khi* hoàn tất các bản sửa cho `F-P0-01`–`F-P0-04` và các lỗi P1.
- **Độ phức tạp:** Lớn (1,0–1,5 ngày thực thi & ghi nhận bằng chứng)
- **Kiểm thử hồi quy liên quan:** Nhật ký PASS và mốc thời gian thực tế trên `AMD64` gốc được ghi nhận trong `docs/windows-acceptance.md`.

---

### P1 — Cao (Vấn Đề Đáng Kể Về Tính Đúng Đắn, Độ Tin Cậy hoặc Tích Hợp)

#### `F-P1-01` — **[RESOLVED trong Wave 1]** Thiết Bị Đã Thu Hồi Có Thể Được Khôi Phục Qua Mã Ghép Nối Tạo Trước Khi Thu Hồi
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `DELETE /api/v1/devices/{device_id}` (`backend/app/routers/core.py:299`) để xóa toàn bộ bản ghi `m.Pairing` của `device.id` ngay trong cùng giao dịch thu hồi. Đã thêm `test_revoking_device_invalidates_pre_revocation_pairing_code_and_blocks_cross_parent_access` trong `backend/tests/test_server_core.py` (đồng thời xác minh cô lập IDOR `404` chéo phụ huynh trên cả `DELETE /devices/{id}` và `POST /devices/{id}/pairing`). Đã xác minh: `16/16` kiểm thử `test_server_core.py` PASS.

#### `F-P1-02` — **[RESOLVED trong Wave 1]** `lifecycle.delete_child()` Đánh Dấu Sai Lệnh Xóa Hồ Sơ Mới Là Đã `applied` Sau Bất Kỳ Lần Xóa Thủ Công Nào Trước Đó
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `backend/app/services/lifecycle.py:37-49` để chỉ kế thừa các phiếu xóa đang chờ xử lý (`previous.status == 'pending'`) vào `prior_receipts` và không bao giờ đánh dấu hoàn tất trước cho `DeletionWipe` xóa hồ sơ mới dựa trên một lệnh xóa thủ công `applied` trong quá khứ. Đã thêm `test_delete_child_does_not_precomplete_wipe_from_earlier_applied_manual_wipe` trong `backend/tests/test_lifecycle.py`. Đã xác minh: `10/10` kiểm thử `test_lifecycle.py` PASS.

#### `F-P1-03` — **[RESOLVED trong Wave 1]** Tranh Chấp Tắt Dịch Vụ Của `wipe_local_data` Làm Hủy Yêu Cầu `POST commands/wipe-ack` Đang Gửi
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Bổ sung callback dọn dẹp `on_wipe_complete` trên `SyncEngine` (`agent/sync_engine.py:94-100, 229-237, 464-474`) được gọi trong khối `finally:` *sau khi* `POST commands/wipe-ack` hoàn tất hoặc thất bại; cập nhật `AgentService.on_command()` (`agent/service_runtime.py:138-149`) để dừng `EnforcementWorker` ngay khi xóa dữ liệu nhưng trì hoãn `self.stopping = True` / `bridge.stop()` sang `finish_wipe_stop()`; và bảo vệ `AgentService.supervise()` (`agent/service_runtime.py:296-300`) khỏi việc gọi `cache.maintain()` / `clock.save()` trên bộ đệm đã xóa trong khi `wipe-ack` đang gửi. Đã thêm kiểm thử bất đồng bộ `test_wipe_local_data_completes_wipe_ack_before_service_teardown` trong `backend/tests/test_lifecycle.py`. Đã xác minh: `10/10` kiểm thử `test_lifecycle.py` PASS.

#### `F-P1-04` — **[RESOLVED trong Wave 2]** Khóa Ghi Toàn Cục SQLite `BEGIN IMMEDIATE` Bị Giữ Xuyên Suốt Argon2id, Băm ZIP Nhiều MB, Đọc `doh.txt` Trên Mỗi Pulse và 17+ Endpoint GET Chỉ Đọc
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `backend/app/services/core_auth.py`, `backend/app/services/children.py`, `backend/app/routers/core.py`: đưa bước xác minh/băm Argon2id ra ngoài `BEGIN IMMEDIATE` trên `POST /auth/login`, `POST /auth/child-login` và `PUT /devices/{device_id}/child-pin` theo mô hình 3 pha (kiểm tra IP/khóa nguyên tử ngắn → Argon2id không khóa → ghi nhận phiên/lỗi nguyên tử ngắn kèm kiểm tra lại trạng thái khóa).
  2. Thêm các dependency chụp nhanh WAL `read_parent` và `read_extension` (`BEGIN`) và chuyển toàn bộ 16+ endpoint `GET` chỉ đọc (gồm `/children`, `/children/{id}/devices`, `/devices/{id}/policy`, `/deletions`, `/agent/deletion/{id}`, `/server/binding-info`, `/policy`, `/agent/browser-domain`, `/extension/{status,policy,notices}`, `/audit`, `/children/{id}/{audit,events,requests,collection-health}`, `/admin/accounts`) sang `read_transaction`. Cập nhật `GET /devices/{id}/commands` đọc dưới ảnh chụp WAL trước và chỉ nâng lên `BEGIN IMMEDIATE` khi thực sự có lệnh quá hạn cần hết hạn.
  3. Tách `POST /extension/pulse` để `last_pulse` commit trong một giao dịch ghi ngắn trong khi `build_extension_policy()` chạy dưới ảnh chụp WAL chỉ đọc; lưu đệm `doh.txt` ở cấp module trong `agent/domain_filter.py` (`_load_doh_domains()`) và xác nhận bộ nhớ đệm SHA-256 `(path, size, mtime_ns)` hiện có của `binding.py` chạy ngoài khóa ghi.
  4. **Mức cải thiện đo được (macOS Python 3.13, SQLite WAL thật):** độ trễ chờ lấy khóa ghi SQLite đồng thời trong lúc đang đăng nhập Argon2id giảm từ **trung vị 62,77 ms** (59,1–66,6 ms) xuống **trung vị 0,18 ms** (0,17–0,23 ms) — **giảm ~349×**. Đã xác minh qua `test_readonly_get_routes_and_argon2_login_do_not_hold_sqlite_write_lock`.

#### `F-P1-05` — **[RESOLVED trong Wave 2]** Bảng `v1_device_tokens` Tăng Trưởng Không Giới Hạn Làm Phình Xoay Vòng Token và `v1_deletion_wipes.delivery_digests`
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `backend/app/services/retention.py`: cập nhật `cleanup()` để dọn các token `kind='access'` ngắn hạn đã hết hạn (`expires < instant`) và các token `kind='refresh'` đã hết hạn lâu (`expires < instant - 90d`) trong khi vẫn giữ token đang hoạt động, refresh token đã dùng nhưng chưa hết hạn (để phát hiện tái sử dụng refresh token) và refresh token mới hết hạn gần đây (để lấy lệnh xóa ngoại tuyến).
  2. `backend/app/services/core_auth.py`: giới hạn câu lệnh thu hồi access token trong `rotate()` chỉ cập nhật các dòng `revoked=0` thay vì ghi lại toàn bộ lịch sử.
  3. `backend/app/services/lifecycle.py`: giới hạn `v1_deletion_wipes.delivery_digests` ở tối đa 4 digest `refresh` + 2 digest `access` gần nhất cho mỗi thiết bị (tổng ≤6 digest bất kể lịch sử xoay vòng) mà vẫn giữ nguyên khả năng xác thực lệnh xóa cho trạng thái hoạt động, đã thu hồi và xoay vòng không rõ ràng.
  4. Đã xác minh qua `test_retention_prunes_expired_device_tokens_and_bounds_deletion_wipe_digests`.

#### `F-P1-06` — **[RESOLVED trong Wave 2]** `core_reports.py` Dùng `v1_households.timezone` Tĩnh Thay Vì `policy.timezone` / `QuotaPeriodState` Đang Hiệu Lực
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `backend/app/services/core.py`: đồng bộ `v1_households.timezone` với `policy.timezone` bên trong `publish_policy()` và bổ sung hai hàm chỉ đọc `active_child_policy()` và `peek_quota_period()`.
  2. `backend/app/services/core_reports.py`: cập nhật `report()` và `_today_quota_summary()` để tuân theo `QuotaPeriodState` thông qua `peek_quota_period()` khi chuyển đổi múi giờ về sau (trong khi vẫn giữ đúng truy vấn cửa sổ lịch sử có DST), đảm bảo ngày, thời lượng đã dùng và lượt cộng `+15m` của `today_quota` luôn nhất quán với `heartbeat()` ở các múi giờ khác mặc định.
  3. Đã xác minh qua `test_reports_use_active_policy_timezone_and_quota_period_state_for_non_default_zone` cùng toàn bộ bộ kiểm thử hồi quy báo cáo DST (`61/61` bộ backend PASS).

#### `F-P1-07` — **[RESOLVED trong Wave 1]** Kiểm Thử Tự Động Bị Hỏng Trên `HEAD` (`test_legacy_safety.py`) & Lộ Văn Phong Phụ Huynh Trong Ứng Dụng Khay Cho Trẻ
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `agent/child_tray.py:51,158` để gắn `_REQUEST_STATUSES` với `_TERMS['requests']['childStatuses']` (`Bố mẹ đã đồng ý` / `Đang chờ bố mẹ` / `Bố mẹ chưa đồng ý`) thay vì `statuses` mang tính quản trị của phụ huynh. Cập nhật các chuỗi chữ cũ trước thời điểm có hệ thống thiết kế trong `backend/tests/test_legacy_safety.py:213,226` (`v1 → v2`, `Chặn trang web`) trong khi giữ nguyên toàn bộ độ bao phủ hành vi và bổ sung khẳng định cho trạng thái `pending` và `denied` của trẻ. Đã xác minh: `48/48` kiểm thử PASS trên `test_legacy_safety.py`, `test_companion_ui.py` và `test_design_system.py`.

#### `F-P1-08` — **[RESOLVED trong Wave 1 — Chờ Xác Minh UAC Windows Gốc tại `F-P0-05`]** `packaging/CaiDat_MayCon.bat` Lỗi Sau Khi Nâng Quyền UAC (Mất Thư Mục Làm Việc) và Mở Trùng Trình Hướng Dẫn Cài Đặt
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết ở mã nguồn & kiểm thử tĩnh (2026-12-24); Chờ xác minh Windows gốc (`F-P0-05`)**
- **Cách khắc phục:** Cập nhật `packaging/CaiDat_MayCon.bat` (thuần ASCII) để nhận diện cả cấu trúc giải nén ZIP (`OGK-Agent\`) lẫn cấu trúc kho mã (`dist\OGK-Agent\`), đặt lại thư mục làm việc qua `cd /d "%WORK_DIR%"` sau khi nâng quyền UAC, truyền tường minh `-Source "%BUNDLE_DIR%" -SkipWizard` khi Cài đặt (loại bỏ việc mở trùng wizard) và `-Source "%BUNDLE_DIR%"` khi Cập nhật. Cập nhật `packaging/install-windows.ps1` để phân giải đường dẫn tương đối `$Source` theo `$PSScriptRoot`/gốc repo (`IsPathRooted`) và dùng cú pháp khôi phục chuẩn `restart/5000/restart/15000//0`. Đã xác minh trong `test_kids_package_and_caidat_launcher_enforce_protected_install_and_single_wizard` và `test_windows_double_click_launcher_is_pure_ascii_uac_safe_and_secret_free`.

#### `F-P1-09` — **[RESOLVED trong Wave 2]** `setup_server.py --launch` và `KhoiDong_ChaMe.{bat,sh}` Xung Đột Với Lời Nhắc Mật Khẩu Legacy Vô Điều Kiện Của `backend/serve.py` (Cùng Lệch SAN Do Đổi IP DHCP)
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `backend/serve.py`: bổ sung kiểm tra SQLite chỉ đọc gọn nhẹ `_v1_db_provisioned()` trước lời nhắc `getpass.getpass(...)` legacy, nhờ đó các bản cài đặt v1 đã khởi tạo (`setup_server.py --launch`, `KhoiDong_ChaMe.{bat,sh}`, khởi động lại không giao diện) không bao giờ bị chặn ở lời nhắc mật khẩu legacy không dùng đến, trong khi lượt chạy legacy chưa khởi tạo vẫn hỏi như cũ.
  2. `backend/scripts/setup_server.py`: thêm `_extract_cert_san_hosts()`, so sánh các IP LAN phát hiện được với SAN của chứng chỉ (`san_hosts`, `san_mismatch`), giữ nguyên host có trong SAN chứng chỉ cho các URL HTTPS, và xuất cảnh báo lệch rõ ràng kèm hướng dẫn DHCP/xoay TLS trong cả `VERIFICATION.txt` và `_print_summary()`.
  3. Đã xác minh qua `test_serve_skips_legacy_password_prompt_when_v1_db_provisioned_and_prompts_when_unprovisioned` và `test_setup_server_detects_dhcp_lan_ip_san_mismatch_and_warns_visibly`.

#### `F-P1-10` — **[RESOLVED trong Wave 2]** `DNSProxy` Không Bắt `OSError` Socket TCP/UDP Gây Sập Dịch Vụ & Đích CNAME Chứa Dấu Gạch Dưới Hợp Lệ Gây `SERVFAIL`/Lỗi Giả
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `agent/dns_proxy.py`: bọc `to_wire()`/`sendto()` trong `_datagram()` trước `(OSError, dns.exception.DNSException)`, bắt `OSError` trong `_connection()` và quanh `writer.close()`/`await writer.wait_closed()`, đồng thời tách nhóm tác vụ đang xử lý của TCP (`_tcp_tasks`, giới hạn ở `max(1, max_inflight // 4)`) khỏi UDP (`_udp_tasks`, `max_inflight`) để các client TCP rảnh rỗi không thể làm đói truy vấn UDP.
  2. `agent/domain_filter.py` & `agent/dns_proxy.py`: bổ sung tham số tùy chọn `allow_underscore=True` trên `hostname()` / `DomainFilter.decision()` chỉ dùng riêng khi kiểm tra bản ghi trả lời CNAME/DNAME (vẫn giữ nghiêm ngặt `hostname()` mặc định cho cấu hình/chính sách), loại bỏ `SERVFAIL`/`dns_upstream_unavailable` giả trên các bí danh CDN có dấu gạch dưới trong khi vẫn từ chối các CNAME gạch dưới trỏ tới tên miền bị chặn.
  3. Đã xác minh qua `test_dns_proxy_survives_tcp_wait_closed_and_udp_sendto_oserror_without_failing`, `test_dns_proxy_handles_underscore_cname_targets_allowed_and_blocked` và `test_dns_proxy_tcp_inflight_cap_does_not_starve_udp_queries`.

#### `F-P1-11` — **[RESOLVED trong Waves 1–2]** Khoảng Trống Độ Tin Cậy Khi Sập & Tắt Máy Của Agent: Thiếu `SvcShutdown`, Vòng Lặp Sập Do `refresh_pending=True`, và Thay Đổi Tkinter Ngoài Luồng Chính Trong `setup_wizard.py`
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24); Chờ xác nhận khởi động lại trên Windows gốc (`F-P0-05`)**
- **Cách khắc phục:**
  1. `agent/windows_service.py`: thêm `SvcShutdown()` ủy quyền cho `SvcStop()` (đăng ký `SERVICE_ACCEPT_SHUTDOWN` để khi Windows khởi động lại/tắt máy sẽ xả sạch bộ đếm/khoảng thời gian và khôi phục DNS gọn gàng) và tách hàm `request_service_stop()` an toàn với vòng lặp đã đóng.
  2. `agent/sync_engine.py`: thêm `AmbiguousRefreshError(RuntimeError)`, xóa cờ `refresh_pending` khi gặp `httpx.ConnectError` trước khi truyền, và bắt `AmbiguousRefreshError` trong `heartbeat_loop`, `outbox_loop` và `websocket_loop` để trường hợp làm mới token không rõ ràng thực sự sẽ hạ cấp an toàn về chế độ thực thi ngoại tuyến kèm chẩn đoán hiển thị thay vì làm sập `AgentService.run()`.
  3. `agent/setup_wizard.py` (Wave 1): chụp toàn bộ biến Tk trên luồng GUI chính và đẩy `code_var.set('')` qua `root.after(0, ...)`.
  4. Đã xác minh qua `test_windows_service_defines_svc_shutdown_and_safely_stops_closed_loop`, `test_refresh_pending_degrades_to_offline_instead_of_crashing_service_and_connect_error_does_not_lock_out` và `test_setup_wizard_refuses_unprotected_service_install_sets_safe_scm_recovery_and_persists_ca_file`.

#### `F-P1-12` — **[RESOLVED trong Wave 2]** `QueuePressure` (`503`) Khi Trẻ Gửi Yêu Cầu Làm Đói Heartbeat Khay & Sập Dịch Vụ; Một Biên Nhận `conflict` Đơn Lẻ Gây Nghẽn Đầu Hàng Đợi Outbox
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `agent/child_tray.py`: trong `poll_network()`, các phản hồi `HTTPStatusError` khác `403` trên `/v1/tray/appeals` (bao gồm `503 QueuePressure`) phát ra `('appeal_failed', status_code)` để hiện hộp thoại thông báo tiếng Việt thay vì xếp hàng lại vô hạn trước `/v1/tray/heartbeat` (và các lỗi 4xx khác `403` của `/display-receipt` không còn làm tắc vòng lặp).
  2. `agent/local_cache.py` & `agent/sync_engine.py`: trong `LocalCache.receipt()`, các trạng thái bị máy chủ cách ly (`conflict`, `deleted_profile`) được đếm bền vững trong `state['quarantined_events']`, ghi nhật ký chẩn đoán an toàn (`outbox_events_quarantined`) và gỡ khỏi `outbox` đang hoạt động để một dòng không hợp lệ không bao giờ chặn đầu hàng đợi của các lô hoạt động hoặc yêu cầu tiếp theo của trẻ (không làm yếu kiểm tra khớp `batch_id`/khóa và không phá lược đồ nghiêm ngặt của `CollectionHealth`).
  3. Đã xác minh qua `test_child_tray_queue_pressure_503_on_appeal_does_not_starve_heartbeats` và `test_single_conflict_event_quarantines_without_head_of_line_blocking_uploads_or_appeals`.

#### `F-P1-13` — **[RESOLVED trong Wave 2]** Hiển Thị Hạn Mức Ngày Của Ứng Dụng Khay Bỏ Qua Vĩnh Viễn Các Lượt Cộng `+15m` & Màn Hình Chính Web Trẻ Em Hiển Thị Sai Khi Thiếu Dữ Liệu Thành Đủ Hạn Mức Ngày
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `agent/service_runtime.py`: cập nhật `_current_daily_limit_seconds()` đọc `QuotaSnapshot['limit_seconds']` (dự phòng `effective_limit_seconds`) và cộng thêm các lượt cấp `add_15m` cùng ngày đã áp dụng cục bộ từ `command_state['grants']` khi ngoại tuyến.
  2. `child-app/child-views.js`: cập nhật `renderHomeHero()` để khi thiếu dữ liệu đo đạc hôm nay (`!hasTodayData`) sẽ vẽ vòng tròn rỗng trung tính (`stroke-dashoffset == stroke-dasharray`) và hiển thị `"Chưa có dữ liệu"` làm nội dung chính `.child-ring-value` thay vì hiển thị đủ hạn mức ngày.
  3. Đã xác minh qua `test_companion_daily_limit_reflects_online_snapshot_limit_seconds_and_offline_grants` và `F-P1-13 & F-P1-15` trong `frontend-tests/v1.test.cjs`.

#### `F-P1-14` — **[RESOLVED trong Wave 2]** Popup Extension Làm Rơi Toàn Bộ Mốc Thời Gian Thông Báo Chặn / Gán Sai Nhãn Ứng Dụng Bị Chặn, Mất Mạng Làm Đói Hàng Đợi `work`, và Liên Kết Khiếu Nại/Kết Nối Lại Làm Rơi `device_id`
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `browser-extension/notices.js`: cập nhật hiển thị thông báo để đọc `item.ts` (trước các trường dự phòng legacy), phân biệt nhãn `blocked_app` với `blocked_domain`, và gắn `?device_id=` vào các liên kết kết nối lại `/child/` bằng `device_id || last_device_id`.
  2. `browser-extension/worker.js`: tách các thao tác cục bộ nhanh (`get-status`, `blocked-page`, thực thi điều hướng, gắn lại cầu nối) sang luồng `localWork` độc lập với các lệnh mạng `track()` chậm; bổ sung gộp lịch `scheduleTrack()` và lùi lũy thừa giới hạn khi ngoại tuyến (`5s → 30s`) đồng thời tránh các lần hết giờ thừa của `syncV1Policy()` khi đã ngoại tuyến; thêm `device_id` vào phản hồi `blocked-page` và giữ lại `last_device_id` khi ngắt kết nối (chỉ xóa trong `resetTrustedOrigin`).
  3. `browser-extension/blocked.js` & `child-app/v1.js`: truyền `?device_id=` vào các liên kết bảng điều khiển & khiếu nại `/child/` và xóa sạch các tham số truy vấn (`device_id`, `web_request`, `host`) qua `history.replaceState` ngay cả khi không có `device_id`.
  4. Đã xác minh qua kiểm thử `F-P1-14` trong `browser-extension/tests/v1.test.cjs` (`33/33` kiểm thử Node PASS).

#### `F-P1-15` — **[RESOLVED trong Wave 2]** Lỗi Tích Hợp Bảng Điều Khiển Phụ Huynh: Polling 3 s Phá Hỏng Menu Đang Mở, Bộ Lọc Ngày Báo Cáo Làm Hỏng Nhiều Tab, Lỗi 422 Chính Sách Mờ Mịt, và Kẹt Đăng Xuất Khi Hết Phiên
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:**
  1. `parent-app/script.js`, `parent-app/parent-views.js`, `child-app/v1.js`: bổ sung bỏ qua vẽ lại theo khóa render cho danh sách thiết bị trong `updateDeviceButtons()`, bảo toàn trạng thái mở của `<details>` (`data-details-key`) qua các lần render lại `renderDevicesList()`, và tạm dừng bộ polling nền của phụ huynh (3 s) / trẻ em (15 s) khi gặp `401`/phiên cũ thay vì lặp thông báo lỗi.
  2. `backend/app/assets/v1-reports.js` & `parent-app/script.js`: thêm `reportStartBounds(days, todayIso)` để chặn biên `min`/`max` của `#report-start` và xóa giá trị ngoài khoảng khi đổi `#range`; cô lập lỗi của báo cáo có lọc khỏi `baseReport`, `audit` và `requests` để bộ lọc không hợp lệ không bao giờ làm trống Tổng quan, Nhật ký hay Yêu cầu.
  3. `parent-app/policy-editor.js` & `backend/app/assets/v1-api.js`: căn chỉnh `validateBeforePublish()` với ràng buộc của Pydantic (`school_portals` & `domain_rules` hợp lệ/chữ thường, không trùng tên miền hay nhóm ứng dụng, hậu tố `.exe` trên `process_name`, giới hạn phút `0..1440`) và định dạng mảng `detail` 422 của FastAPI thành chuỗi trường+thông điệp dễ hiểu trong `formatAPIError()`.
  4. `backend/app/assets/v1-api.js` & `parent-app/v1-auth.js`: cập nhật `API.logout()` để xóa `this.csrf = null` trong `finally`, bỏ qua lỗi `401`/CSRF cũ khi đăng xuất và bỏ qua `POST auth/logout` khi `this.csrf` là null; ẩn `#logout` trong `v1-auth.js` cho đến khi đã xác thực.
  5. Đã xác minh qua kiểm thử `F-P1-13 & F-P1-15` trong `frontend-tests/v1.test.cjs` (`33/33` kiểm thử Node PASS).

#### `F-P1-16` — **[RESOLVED trong Wave 2]** Đăng Xuất Người Dùng Làm Dừng Vĩnh Viễn Dịch Vụ & Xác Minh Kết Nối Lại Sau Khởi Động Lại Ngoại Tuyến
- **Mức độ:** `P1` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24); Chờ thực thi đăng xuất/khởi động lại trên Windows gốc (`F-P0-05`)**
- **Cách khắc phục:**
  1. **Đăng xuất người dùng / chuyển đổi nhanh người dùng (`agent/service_runtime.py`, `agent/service_cli.py`):** Tách `SessionChanged(RuntimeError)` (phiên tương tác kết thúc hoặc chuyển đổi) khỏi `VisibilityUnavailable` (thiếu biểu tượng khay >15 s trong khi phiên đang hoạt động). `service_cli.run()` nay dọn sạch bridge, thông tin bàn giao, tiến trình khay và transport của phiên cũ khi gặp `SessionChanged`, rồi quay về trạng thái chờ trước đăng nhập (`wait_active_session`) để cấp thông tin IPC mới xoay vòng ở lần đăng nhập kế tiếp — trong khi `VisibilityUnavailable` vẫn dừng dịch vụ ngay lập tức theo SPEC F5.8.
  2. **Giữ nguyên ngữ nghĩa fail-open khi khởi động lại ngoại tuyến theo Quyết định #18 & #23:** Xác nhận việc `TrustedClock.expired()` trả về `True` khi khởi động lại không chắc chắn (`boot_id` thay đổi) là chính sách fail-open đã được phê duyệt tường minh (`AGENTS.md` #18, `agent/SERVICE.md:198-200`, `test_seven_day_expiry_survives_restart_wall_changes_and_ambiguous_reboot`) vì bộ đếm uptime đơn điệu bị đặt lại qua lần khởi động lại và không thể chặn TTL ngoại tuyến 7 ngày trước việc lùi đồng hồ CMOS; thời lượng đã dùng và mốc qua ngày đóng băng vẫn được bảo toàn không bị xóa, và khi kết nối mạng trở lại `TrustedClock` sẽ tự động đối soát và khôi phục thực thi `active()` mà không cần khởi động lại dịch vụ.
  3. Đã xác minh qua `test_service_cli_rotates_session_across_logoff_and_relogon_while_still_stopping_on_visibility_loss` và `test_offline_reboot_reconciles_and_resumes_enforcement_automatically_on_reconnect`. *(Lưu ý: đợt rà soát mục tiêu Wave 1 cũng đã xác minh phục hồi gửi lại xác nhận xóa sau khởi động lại trong `service_cli.py:126-135` và ghi nhận ranh giới tin cậy ban đầu của extension trên mạng LAN không quản trị.)*

---

### P2 — Trung Bình (Cải Thiện Quan Trọng Về Khả Năng Bảo Trì, Gia Cố Bảo Mật, Hiệu Năng hoặc Trải Nghiệm)

#### `F-P2-01` — **[RESOLVED trong Wave 3]** Tiêm Tiêu Đề Host (Host Header Injection) Tại `/kids/`, `public-trust.zip`, `SHA256SUMS.txt` và `/api/v1/server/binding-info`
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `backend/app/services/binding.py:resolve_lan_urls()` để khi chứng chỉ có SAN, `req_host` chỉ được chấp nhận nếu xuất hiện trong `san_hosts`; tiêu đề `Host:` không tin cậy không bao giờ rò rỉ vào `/kids/`, `SHA256SUMS.txt` hay `/api/v1/server/binding-info`. Đã xác minh qua `test_forged_host_header_never_injects_untrusted_origin_into_kids_or_binding_info`.

#### `F-P2-02` — **[RESOLVED trong Wave 3]** Thiếu Các Tiêu Đề Bảo Mật HTTP Trên Bảng Điều Khiển Web & Swagger UI `/api/v1/docs` Không Xác Thực Có Tham Chiếu CDN Ngoài
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Tắt mặc định `docs_url`, `redoc_url` và `openapi_url` trên `backend/app/core_app.py` (chỉ bật khi có `MMT_ENABLE_API_DOCS=1`) và thêm `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Content-Security-Policy` cùng nguồn nghiêm ngặt (`script-src 'self'`, `frame-ancestors 'none'`) và HTTPS `Strict-Transport-Security` trong `backend/app/middleware/cache.py`. Đã xác minh qua `test_security_headers_api_docs_disabled_z_command_expiry_and_request_ordering` và `test_api_compatibility.py`.

#### `F-P2-03` — **[RESOLVED trong Wave 3]** Lộ Tên Tài Khoản `child-view` Không Giới Hạn Tốc Độ & Thiếu Bản Ghi Kiểm Toán/Bảo Mật Cho Tái Sử Dụng Refresh Token và Đặt Lại Mật Khẩu Admin Qua CLI
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Thống nhất luồng từ chối `child-view` trong `backend/app/services/core_auth.py:login()` để chạy cân bằng thời gian Argon2id (`DUMMY_HASH`) sau bước giới hạn tốc độ IP và trả về `401 Invalid credentials`; ghi nhận `SecurityEvent(type='enforcement_fault', reason_code='refresh_token_reuse')` + `commands.defer_notify()` khi phát hiện tái sử dụng refresh token trong `rotate()`; bổ sung bản ghi kiểm toán `credentials_reset` với `child_id=None` cho thao tác đặt lại mật khẩu admin và phụ huynh chưa có con qua CLI trong `backend/scripts/database.py`. Đã xác minh qua `test_p2_security_and_protocol_hardening_oracle_reuse_pending_ack_and_batch_bounds` và `test_database_admin.py`.

#### `F-P2-04` — **[RESOLVED trong Wave 3 — Giữ Nguyên Phạm Vi Một Token Extension]** Các Lỗi Giao Thức & Truy Vấn Ở Backend
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Phân tích `expires_at` bằng `datetime.fromisoformat()` trong `GET /children/{id}/devices`; từ chối `ack.status == 'pending'` không phải trạng thái kết thúc với mã `422` trong `commands.acknowledge()`; bổ sung kiểm tra mốc thời gian tương lai (`+5m`), thời lượng (`≤90000s`), tối thiểu hóa PSL phía máy chủ và gộp truy vấn DB trong `core.upload()`; nối bảng `RequestState` kèm `ORDER BY created_at DESC` + hỗ trợ `since_ts` trên `child_requests` và `/agent/transparency/requests`. *(Lưu ý: hành vi thay thế thông tin xác thực đơn đang hoạt động trên mỗi thiết bị trong `POST /auth/extension-credential` được giữ nguyên có chủ đích theo kiểm thử bảo mật hiện có `test_extension_issuance_requires_child_csrf_and_replaces_previous_token`.)*

#### `F-P2-05` — **[RESOLVED trong Wave 3]** Xoay Khóa Ký Làm Hỏng Duyệt Khiếu Nại (`dashboard.review()`) và Không Được Đối Chiếu Bởi `binding.load_public_trust()`
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `backend/app/services/dashboard.py:review()` để gắn `key_id = os.getenv('MMT_SIGNING_KEY_ID', 'sign-v1')` khi duyệt khiếu nại tên miền/ứng dụng, và cập nhật `backend/app/services/binding.py:load_public_trust()` để từ chối an toàn nếu `trust.json` thiếu `MMT_SIGNING_KEY_ID` đang hoạt động. Đã xác minh qua `test_appeal_approval_after_signing_key_rotation_uses_active_key_id` và `test_forged_host_header_never_injects_untrusted_origin_into_kids_or_binding_info`.

#### `F-P2-06` — **[RESOLVED trong Wave 3]** Các Trường Hợp Biên Về Thực Thi & Mạng Của Agent
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Bổ sung lùi lũy thừa giới hạn (`1s → 30s`) cho `SyncEngine.websocket_loop()` mà không ghi đè trạng thái `self.online` do HTTP quản lý (đánh thức `heartbeat_loop` khi ngắt kết nối/401 để làm mới token kịp thời); bọc lời gọi `POST commands/ack` tức thời trong `_deliver()` để lỗi ACK tạm thời không làm hủy `quota_heartbeat()`; kiểm tra lại `schedule_override()` và `remaining() > 0` sau `pre_lock_delay` trong `EnforcementWorker.step()`; bọc các lượt thử lại `manual_lock()` trong `supervise()` tránh ngoại lệ không được bắt. Đã xác minh qua `test_p2_agent_deliver_ack_resilience_pre_lock_recheck_and_bootstrap_cleanup`.

#### `F-P2-07` — **[RESOLVED trong Wave 3 — Phạm Vi Giới Hạn]** Chi Phí Tài Nguyên & I/O Của Agent
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Dùng chung một thể hiện `DomainTable` trên `AgentService._domain_table` qua các lần nạp lại chính sách (tránh phân tích lại PSL 250 KB); bổ sung đồng bộ luồng `_DIAG_LOCK` và theo dõi ACL thư mục một lần (`_PROTECTED_DIRS`) trong `agent/startup_diagnostics.py`. *(Việc tinh chỉnh thêm tần suất polling khay / tiết lưu fsync bộ đếm được hoãn trong giai đoạn đóng băng tính năng để tránh rủi ro sai lệch thời gian trước khi nghiệm thu bấm giờ trên Windows x64.)*

#### `F-P2-08` — **[RESOLVED trong Wave 3]** Các Điểm Nghẽn Hiệu Năng Ở Backend
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Tái sử dụng singleton `extension_policy._domain_table()` trong `core_reports.py` và `dashboard.py`; nhả `browser_timing._lock` trước các lệnh gọi SQLite `db.get(ExtensionCredential, ...)`; bổ sung 4 chỉ mục kết hợp SQLite (`ix_v1_activity_child_ts`, `ix_v1_activity_device_ts`, `ix_v1_commands_device_status_seq`, `ix_v1_requests_child`) trong `backend/app/core_models.py` (cùng với việc lưu đệm `doh.txt` ở Phase 2C và gộp truy vấn `core.upload()` ở Phase 3A). Đã xác minh qua `test_database_admin.py` và `74/74` bộ kiểm thử backend.

#### `F-P2-09` — **[RESOLVED trong Wave 3 — Phạm Vi Giới Hạn]** Khoảng Trống Hoàn Thiện Về Vòng Đời, Gỡ Cài Đặt & Dự Phòng Legacy
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Xóa tệp `bootstrap.json` dạng văn bản thuần (`service_cli._cleanup_provision_file()`) ngay sau khi bước khởi tạo DPAPI SYSTEM ghi thành công; tắt mặc định dịch vụ khám phá legacy UDP cổng 8889 `lan_discovery` trên các máy chủ HTTPS v1 đã khởi tạo (`backend/app/bootstrap.py`, chỉ bật lại khi có `MMT_ENABLE_LEGACY_DISCOVERY=1`). *(Lưu ý: bước phát lại khôi phục DNS trước khi chạy `OGK-Agent.exe remove` và việc gỡ router legacy được giữ thận trọng nhằm bảo toàn `test_api_compatibility.py` và kịch bản hoàn tác gỡ cài đặt Windows sạch sẽ trong `F-P0-05`.)*

#### `F-P2-10` — **[RESOLVED trong Wave 3]** Lỗi Luồng Công Việc & Khả Năng Tiếp Cận Trên Giao Diện Phụ Huynh
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Sửa đích áp dụng khi duyệt khiếu nại `allow_domain`/`allow_app` trong `parent-app/script.js` để ưu tiên `request.device_id || selectedDeviceId`; cập nhật `loadWipes()` trong `parent-app/lifecycle.js` hiển thị nhãn ngắn thân thiện kèm `<details>` thu gọn cho mã kỹ thuật; khôi phục tiêu điểm bàn phím khi thay đổi `row.action` trong `parent-app/policy-editor.js`; thêm `role="presentation"` cho các khung bọc tablist `.sidebar-group` trong `parent-app/index.html`. *(Lưu ý: `GET /` trong `backend/app/routers/portal.py` được giữ tương thích có chủ đích vì `backend/tests/test_api_compatibility.py` chốt chặt hợp đồng phản hồi của nó.)* Đã xác minh qua kiểm thử hồi quy `F-P2-10` trong `frontend-tests/v1.test.cjs` (18/18 PASS).

#### `F-P2-11` — **[RESOLVED trong Wave 3]** Độ Tương Phản Hệ Thống Thiết Kế, Phông Chữ Cục Bộ & Thuật Ngữ Kỹ Thuật Còn Sót
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Cập nhật `design-system/tokens.json` để mọi cặp màu chữ/nền và nút hành động cốt lõi đều đạt chuẩn WCAG AA (≥4.5:1: `brand.primary #2E54DB`, `text.secondary #475569`, `text.muted #5A6577`, `success.hover #15803D`, `warning.hover #B45309`), đồng bộ `typography.web.fontSans` sang `'Plus Jakarta Sans'`, import `./fonts.css` trong `backend/app/assets/v1.css`, sinh lại toàn bộ 13 tài nguyên thiết kế qua `design-system/generate.py`, loại bỏ thuật ngữ kỹ thuật/học thuật (`NT6`, `DNS-over-HTTPS`, `OGK-Agent`, `chính sách`) khỏi các chuỗi hiển thị cho người dùng trong `browser-extension/policy_eval.js`, và thống nhất đại từ xưng hô của trẻ (`"con"`) trong `child-app/request-submit.js`. Đã xác minh qua `test_p2_11_wcag_aa_contrast_bundled_fonts_and_clean_user_terminology` trong `backend/tests/test_design_system.py` (5/5 PASS) và `design-system/generate.py --check`.

#### `F-P2-12` — **[RESOLVED MỘT PHẦN / CHỦ ĐỘNG HOÃN THẬN TRỌNG trong Wave 3]** Mã Nguồn và Tài Nguyên Chết, Legacy và Trùng Lặp
- **Mức độ:** `P2` · **Trạng thái:** **Giải quyết một phần (2026-12-24); Giữ lại thận trọng phần tương thích backend/extension legacy**
- **Cách khắc phục:** Đã kiểm chứng không còn tham chiếu nào trong kho mã và gỡ bỏ `backend/app/assets/chart.umd.js` (~200 KB gói không dùng) cùng tệp fixture dev bị theo dõi `agent/config.json` (vốn đã nằm trong `.gitignore`, ghi cứng `http://127.0.0.1:8008`).
- **Phần hoãn lại (có chủ đích trong giai đoạn đóng băng tính năng):** Các router/bảng backend legacy (`backend/app/routers/*`, `portal.py`) và đường dẫn kiểm thử extension legacy (`browser-extension/tests/worker.test.cjs`) được giữ lại cho đến sau nghiệm thu để `test_api_compatibility.py` cùng các bộ kiểm thử tương thích hiện có không bị phá vỡ hợp đồng API trong giai đoạn đóng băng tính năng.

#### `F-P2-13` — **[RESOLVED trong Wave 3]** Lỗi Trong Bộ Script Nghiệm Thu Windows (`run-windows-acceptance.ps1`, `run-windows-block2.ps1`)
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh tĩnh (2026-12-24); Chờ thực thi trên Windows gốc (`F-P0-05`)**
- **Cách khắc phục:** Loại bỏ các định nghĩa trùng lặp của `Invoke-PythonStdin` và `Invoke-NativeCaptured` trong `packaging/run-windows-acceptance.ps1`; làm cho cả `run-windows-acceptance.ps1` và `run-windows-block2.ps1` thoát với mã lỗi `1` mỗi khi có bất kỳ kết quả `FAIL` nào; bọc thao tác đặt lại mật khẩu tài khoản `$ChildAccount` đã tồn tại sau cờ `-AllowResetExistingChildPassword`; giữ nguyên thuần ASCII (`<128`). Đã xác minh qua `test_windows_acceptance_scripts_have_no_duplicate_helpers_exit_nonzero_on_fail_and_stay_ascii`.

#### `F-P2-14` — **[RESOLVED trong Wave 3]** Tài Liệu Lệch Pha & Khoảng Trống Độ Bao Phủ Kiểm Thử Tự Động
- **Mức độ:** `P2` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Đồng bộ `README.md` (sửa ghi chú TLS của `KhoiDong_ChaMe`, bổ sung tài liệu cho `/kids/`, `/api/v1/server/binding-info`, `OGK-Agent-Windows.zip`/`public-trust.zip` và `design-system/generate.py --check`), `PRIVACY.md` (thêm phạm vi chỉ công khai của `/kids/` và `/api/v1/server/binding-info`, ghi chú UDP 8889 đã ngưng trên v1, chỉnh quyền truy cập `v1_collection_health` thành `P`), và `docs/extension-navigation-blocking.md` (bổ sung `icons/`, `tokens.css`, `notices.css`, `ogk-design.js` vào danh sách tệp extension giải nén). Đã thêm `parent-app/binding-wizard.js`, `parent-app/onboarding-guide.js` và `backend/app/assets/qr-svg.js` vào kiểm tra ký hiệu ES module tĩnh trong `frontend-tests/browser_child_login.test.cjs` (xác minh đủ toàn bộ 16 module JS của bảng điều khiển).

---

### P3 — Dọn Dẹp Nhỏ hoặc Tinh Chỉnh Tùy Chọn

#### `F-P3-01` — Bản Đồ Trạng Thái SQLite Cục Bộ & Bộ Nhớ Đệm Hash Trong Bộ Nhớ Không Giới Hạn
- **Mức độ:** `P3` · **Trạng thái:** Confirmed
- **Vị trí:** `agent/local_cache.py:259-261`, `agent/sync_engine.py:37, 63, 81, 242-244, 350-352`, `agent/app_enforcer.py:40, 126`
- **Mô tả:** `state['usage']` tích lũy mọi ngày lịch sử vô hạn (tải lên lại ở mỗi lần kết nối lại); `command:<uuid>` và `command_state['grants']` không bao giờ dọn các ngày đã hết hạn; `collection_gaps` gửi lại `POST agent/collection-health` mỗi 60 s một khi không rỗng; `ExecutableHashes._cache` không có cơ chế loại bỏ theo kích thước tối đa.
- **Khắc phục:** Dọn `usage` và `grants` cũ hơn 90 ngày, dọn các `command:<uuid>` đã kết thúc sau cửa sổ xác nhận + hết hạn, chỉ gửi `collection-health` khi bộ đếm thay đổi, và giới hạn `ExecutableHashes._cache` (ví dụ LRU 2.048 mục). · **Độ phức tạp:** Nhỏ.

#### `F-P3-02` — Các Trường Hợp Biên Nhỏ Ở Giao Thức Agent & Backend
- **Mức độ:** `P3` · **Trạng thái:** Confirmed
- **Vị trí:** `agent/child_tray.py:219-222, 503-506, 725-727`, `agent/setup_wizard.py:196-201, 448`, `agent/dns_proxy.py:658-660`, `agent/sync_engine.py:65-69`, `agent/time_enforcer.py:181-185`, `agent/local_recovery.py:47`, `agent/service_runtime.py:159-160`, `agent/platform_adapters.py:69`, `agent/windows_service.py:44-45`, `agent/loopback.py:176`, `backend/app/routers/core.py:641`, `backend/app/services/{lifecycle.py:115,extension_policy.py:87,commands.py:109}`, `backend/app/settings.py:12-15`
- **Mô tả:** Tổng hợp các trường hợp biên nhỏ:
  - `child_tray.py`: `report('events')` phân tích `ts` không có `try/except`; `received_messages.clear()` ở mốc 512 có thể phát lại một tin nhắn đang hoạt động; `Win32Icon.close()` chưa bọc lỗi `NIM_DELETE` trước `DestroyWindow`.
  - `setup_wizard.py`: `archive.read(info)` đọc trước khi đối chiếu kích thước giải nén thực tế với `_MAX_TRUST_ENTRY_BYTES`; `prefix_var` không có widget GUI.
  - `dns_proxy.py:658`: `close()` chưa xóa `_recent_fault_notices`/`_fault_notice_inflight`.
  - `sync_engine.py:65`: `schedule_exception` cũ thiếu `notify = False` (phát `override_granted` thừa).
  - `time_enforcer.py:181`: tụt qua nhiều ngưỡng cùng lúc sẽ phát đồng thời cả 3 cảnh báo 10m/5m/1m; `local_recovery.py:47` tạm ẩn các lượt cộng cùng ngày cho đến khi kết nối lại; `manual_lock` ngủ 3 s trước `LockWorkStation()` (lưu ý mâu thuẫn với câu "no extra grace" tại `shared/contracts/README.md:137` và chỉ còn dư <2 s cho SLA 5 s).
  - `platform_adapters.py:69`: lọc tiến trình SYSTEM theo tên tiếng Anh địa phương hóa thay vì SID (`S-1-5-18`/`19`/`20`); `windows_service.py:44` gọi `call_soon_threadsafe` không kiểm tra `is_closed()`; `loopback.py:176` chỉ kiểm tra `Content-Length`, chưa xử lý luồng chunked.
  - Backend: kiểm tra `Bearer` trên `/commands/wipe-ack` phân biệt hoa thường; gửi lại ACK xóa đã áp dụng làm cập nhật `completed_at`; `daily_limit_seconds` của tên miền con không hết hạn trong `extension_policy.py`; lệnh `add_15m` chéo thiết bị hết hạn sau 5 phút nếu thiết bị đích ngoại tuyến dù thiết bị anh em đã nhận; `CORS_ALLOWED_ORIGINS` mặc định có chứa `http://localhost:3000`.
- **Khắc phục:** Xử lý dần trong quá trình ổn định (ưu tiên độ trễ `manual_lock` so với SLA 5 s và kiểm tra SID của `platform_adapters.py` cho Windows không phải tiếng Anh). · **Độ phức tạp:** Nhỏ–Trung bình.

#### `F-P3-03` — **[RESOLVED trong Wave 3]** Thiếu Hiddenimports Đóng Gói (`agent.monitor`, `pywintypes`)
- **Mức độ:** `P3` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Đã thêm `'agent.monitor'` và `'pywintypes'` vào `hiddenimports` trong `packaging/windows-agent.spec` và thêm `'agent.monitor'` vào `agent/bundle_check.py:CORE_MODULES`, được xác minh bởi `test_ui_theme_tokens_bundle_registration_and_clean_vietnamese_formatters`. *(Việc xác minh lại `windows-build.txt` trên Windows x64 gốc thuộc phạm vi `F-P0-05`.)*

#### `F-P3-04` — Tinh Chỉnh Nhỏ Ở Frontend & Extension
- **Mức độ:** `P3` · **Trạng thái:** Confirmed
- **Vị trí:** `child-app/child-views.js:446-453`, `parent-app/index.html:234`, `parent-app/script.js:694-699, 868-885`, `backend/app/assets/{v1.css,v1-reports.js:388-419,v1-api.js:58,98}`, `browser-extension/worker.js:432`
- **Mô tả:** Màn hình miễn trừ an toàn của trẻ bỏ sót `bocongan.gov.vn`/`moet.gov.vn` và chưa khử trùng lặp; ô nhập ngoại lệ lịch thiếu thuộc tính `min` và không reset biểu mẫu; `v1.css` (3.615 dòng) có khối selector/media trùng lặp và chú thích cũ; biểu đồ SVG `v1-reports.js` vẽ các cột thiếu dữ liệu giống hệt mốc `0 phút` đã xác nhận; `v1-api.js` gửi `Content-Type: application/json` trên các yêu cầu `GET`/`DELETE` không có thân và `pages()` giả định `path` không chứa `?`; `worker.js:432` cắt bỏ `www.` trên tên miền ccSLD 2 nhãn (`www.co.uk`).
- **Khắc phục:** Dọn dẹp dần sau khi xong các bản sửa P0/P1. · **Độ phức tạp:** Nhỏ.

#### `F-P3-05` — **[RESOLVED trong Wave 3]** Cảnh Báo Deprecation Trong Bộ Kiểm Thử Tự Động (Loại Bỏ 38 Cảnh Báo SQLAlchemy)
- **Mức độ:** `P3` · **Trạng thái:** **Đã giải quyết & xác minh (2026-12-24)**
- **Cách khắc phục:** Thay thế `default=datetime.utcnow` trên toàn bộ `backend/app/models.py` bằng `default=_utcnow` (`datetime.now(timezone.utc).replace(tzinfo=None)`), loại bỏ hoàn toàn 38 cảnh báo deprecation của SQLAlchemy (chỉ còn 2 cảnh báo từ thư viện bên thứ ba là `passlib` và `starlette.testclient`).

#### `F-P3-06` — Các Tính Năng Thưởng Tùy Chọn Được Chủ Động Hoãn
- **Mức độ:** `P3` · **Trạng thái:** Confirmed (theo thiết kế)
- **Vị trí:** `SPEC.md` F1 (thưởng nhiệm vụ) & F5 (TOTP 2FA), `AGENTS.md` dòng 66.
- **Mô tả:** Cả hai đều là hạng mục thưởng tùy chọn tường minh, được hoãn lại cho đến khi vượt qua toàn bộ các cổng nghiệm thu bắt buộc trên Windows x64.

---

## 6. Rủi Ro Tiềm Ẩn Cần Kiểm Thử Thêm

Các rủi ro sau không thể chứng minh hay bác bỏ chỉ bằng phân tích tĩnh hoặc trên macOS mà **bắt buộc** phải kiểm chứng trực tiếp trên phần cứng/máy ảo Windows 10/11 x64 thật:

1. **Âm tính giả của `winfo_viewable()` ở lần vẽ đầu tiên trong `BlockNoticeManager` (`agent/notice_manager.py:308-321`):** Thông báo hệ thống gọi `window.update()` trước `winfo_viewable()`, trong khi thông báo chặn chỉ gọi `update_idletasks()`. Trên Tk của Windows, một cửa sổ chưa map ở lần vẽ đầu có thể trả về `winfo_viewable() == False`, gây `displayed=False` và làm sập `DNSProxy` qua `CompanionBridge.send()`.
2. **DPAPI `LocalSystem` & kế thừa NTFS ACL thực tế trên Windows qua các đợt nâng cấp:** Đặc biệt sau khi sửa `F-P0-01` và kiểm thử `install-windows.ps1 -Mode Update` / `-UseVersionedRelease` / `-PrepareRebootOnLock` trên Windows 10 và Windows 11 x64 với tài khoản không phải Admin `child-test`.
3. **Thực thi & phân tích AST trên PowerShell 5.1 vs. 7 của toàn bộ các script `packaging/*.ps1`:** `test_update_windows_ps1_parses_with_powershell` bị bỏ qua trên macOS, và 4 script còn lại (`build-windows.ps1`, `install-windows.ps1`, `run-windows-acceptance.ps1`, `run-windows-block2.ps1`) chưa có kiểm thử AST trong pytest.
4. **Hoạt động trực tiếp của Secure DNS, SafeSearch, BFCache và extension đa trình duyệt trên Chrome + Edge:** Bao gồm Chrome (chưa từng kiểm thử vật lý), khôi phục chính sách DoH khi sập/gỡ cài đặt, và các phiên chạy đồng thời Chrome + Edge sau khi sửa `F-P2-04`.
5. **Độ lệch thời gian vật lý 1 giờ (`≤ ±30 s/hr`), chế độ ngủ/ngủ đông, khởi động lại và chuyển đổi nhanh người dùng:** Đặc biệt sau khi sửa `F-P0-03`, `F-P1-11` và `F-P1-16`.
6. **Chia sẻ hạn mức đồng thời trên Hai Thiết Bị, đối soát vượt hạn mức khi ngoại tuyến, và xóa hồ sơ/dữ liệu online+offline:** Chưa từng thực thi vật lý (`F-P0-05`).
7. **Các điểm diễn giải đặc tả cần giảng viên xác nhận (`AGENTS.md` #3, #24, #26, #35):**
   - Khóa màn hình Windows gốc ngăn truy cập trình duyệt trên cùng thiết bị tới `tongdai111.vn`/cổng trường học trong khi bị khóa hạn mức (NT6).
   - Coi 60 giây cuối của hạn mức là thời gian ân hạn lưu bài thay vì cộng thêm +60 giây (F1.4).
   - Dùng HTML/JS ES-module thuần thay cho ghi chú minh họa Jinja2+HTMX/React ở SPEC §2.2.
   - Tập kiểm thử 50 miền chặn + 20 miền giáo dục so với bảng phân rã 60 mục của Phụ lục (hiện cả hai đều đã được đáp ứng thông qua `corpus.json`).

---

## 7. Lộ Trình Khắc Phục Theo Thứ Tự Ưu Tiên

Kế hoạch gọn nhất, mang lại giá trị cao nhất để đạt trạng thái sẵn sàng phát hành mà không cần tái cấu trúc không cần thiết:

### Wave 1 — Các Điểm Chặn Bảo Mật & Ổn Định (~1,0 ngày)
1. **`F-P0-03`:** Xóa `self._lock = threading.RLock()` tại `agent/time_enforcer.py:200` và bọc các thao tác cập nhật chính sách/bộ đếm của `SyncEngine` dưới `TimeEnforcer._lock`.
2. **`F-P0-02`:** Làm sạch/chuẩn hóa các tên `.exe` ngoài danh sách cho phép trước khi tạo `BlockExplanation`/`ActivityEvent` trong `agent/app_enforcer.py` và ngăn `ValidationError` thoát khỏi `_app_loop()` hoặc bỏ qua `process.terminate()`.
3. **`F-P0-01` + `F-P1-08`:** Sửa `/kids/` + `OGK-Agent-Windows.zip` + `setup_wizard.py` + `CaiDat_MayCon.bat` để `OGKAgentService` (`LocalSystem`) *chỉ* được cài đặt từ thư mục `C:\Program Files\OGK-Agent` có bảo vệ ACL, `ca_file` được sao chép vào `%ProgramData%\OGK-Agent`, `sc.exe failure` + `failureflag 0` thành công, các thao tác Tk nằm trên luồng chính (`F-P1-11`), và sửa lỗi mất CWD sau UAC + mở trùng wizard.
4. **`F-P0-04`:** Ghim/khóa origin gia đình trong `browser-extension/worker.js` + loại bỏ đường dẫn kết nối `http://` legacy để trang web bên ngoài không thể chiếm quyền extension.
5. **`F-P1-01`, `F-P1-02`, `F-P1-03`:** Xóa `m.Pairing` khi `revoke()`; không bao giờ đánh dấu hoàn tất trước cho `DeletionWipe` mới từ lần xóa thủ công cũ; hoàn tất `POST commands/wipe-ack` trước khi dừng `AgentService`.

### Wave 2 — Độ Tin Cậy Cốt Lõi, Đồng Thời & Toàn Vẹn UX (~1,0 ngày)
6. **`F-P1-04` + `F-P1-05` + `F-P1-06`:** Đưa Argon2id & băm ZIP ra ngoài SQLite `BEGIN IMMEDIATE`, chuyển các endpoint `GET` chỉ đọc sang `read_transaction`, dọn `v1_device_tokens` hết hạn và đồng bộ múi giờ của `core_reports.py` với `QuotaPeriodState`.
7. **`F-P1-07` + `F-P1-09`:** Sửa `agent/child_tray.py:51` (`childStatuses`) và các khẳng định bị hỏng trong `test_legacy_safety.py`; dừng lời nhắc `MMT_PARENT_PASSWORD` legacy trong `backend/serve.py` khi v1 đã được khởi tạo + cảnh báo lệch SAN do DHCP.
8. **`F-P1-10` + `F-P1-11` + `F-P1-12` + `F-P1-16`:** Gia cố `DNSProxy` trước `OSError` TCP/UDP và CNAME chứa dấu gạch dưới; thêm `SvcShutdown` và hạ cấp ngoại tuyến êm ái cho `refresh_pending`; sửa lỗi khay bị đói heartbeat do `503` và cách ly `conflict` trong outbox; giữ thực thi từ bộ đệm khi khởi động lại ngoại tuyến và chuyển trạng thái chờ sạch sẽ qua lần đăng xuất người dùng.
9. **`F-P1-13` + `F-P1-14` + `F-P1-15`:** Sửa hiển thị `limit_seconds` ở ứng dụng khay + màn hình chính trẻ em khi thiếu dữ liệu; sửa `item.ts`/`blocked_app` của `notices.js`, nghẽn hàng đợi ngoại tuyến và truyền `device_id` ở extension; sửa polling 3 s làm đóng `<details>`, chặn biên ngày báo cáo, định dạng/kiểm tra hợp lệ mảng 422 và `logout()` khi hết phiên trên bảng điều khiển phụ huynh.

### Wave 3 — Gia Cố, Vệ Sinh Mã & Tài Liệu (~0,5 ngày)
10. Đóng `F-P2-01` (xác thực tiêu đề Host), `F-P2-02` (tắt `/api/v1/docs` + thêm tiêu đề bảo mật), `F-P2-03` (lộ tên tài khoản + lỗ hổng kiểm toán), `F-P2-04` (`Z` vs `+00:00`, ACK `pending`, giới hạn/PSL `/events/batch`, sắp xếp yêu cầu, token extension đa trình duyệt), `F-P2-05` (xoay khóa ký trong `dashboard.review()`), `F-P2-09` (hoàn tác DNS khi gỡ cài đặt + dọn `bootstrap.json` + tắt UDP 8889 legacy), `F-P2-10` (đích duyệt đa thiết bị + gốc `/`), `F-P2-11` (phông chữ/độ tương phản/thuật ngữ), `F-P2-13` (mã thoát script nghiệm thu + kiểm tra `clock_rollback`), và `F-P2-14` (đồng bộ tài liệu + kiểm thử còn thiếu).

### Wave 4 — Nghiệm Thu Phát Hành Windows 10/11 x64 Gốc (`F-P0-05`, ~1,0–1,5 ngày)
11. Thực thi đầy đủ quy trình build Windows 10/11 x64, cài đặt/cập nhật/gỡ cài đặt có hướng dẫn, các bộ kiểm thử tự động, xác minh Chrome + Edge, bấm giờ 1 giờ và Demo Hai Thiết Bị; ghi nhận toàn bộ bằng chứng ký nghiệm thu trong `docs/windows-acceptance.md`.

---

## 8. Các Vấn Đề Chặn Phát Hành

Các hạng mục sau **bắt buộc** phải được xử lý và xác minh trước khi gắn thẻ phát hành:

- [x] **`F-P0-01`**: Loại bỏ cài đặt `LocalSystem` từ thư mục người dùng có quyền ghi trong `/kids/` + `setup_wizard.py`; sửa `sc.exe failure` + `failureflag 0` + lưu trữ `ca_file`. *(Đã giải quyết ở mã nguồn trong Wave 1; xác nhận trực tiếp trên Windows trong `F-P0-05`)*
- [x] **`F-P0-02`**: Sửa lỗi vượt chặn/sập dịch vụ do `ValidationError` của `AppEnforcer` trên tệp thực thi đổi tên chứa ký tự đặc biệt/Unicode. *(Đã giải quyết trong Wave 1; xác nhận trực tiếp trên Windows trong `F-P0-05`)*
- [x] **`F-P0-03`**: Sửa lỗi `TimeEnforcer` ghi đè `self._lock` trên mỗi nhịp và các thay đổi bộ đếm không đồng bộ trong `SyncEngine`. *(Đã giải quyết trong Wave 1)*
- [x] **`F-P0-04`**: Ngăn trang web bất kỳ chiếm quyền origin của browser extension và đánh cắp lịch sử duyệt web. *(Đã giải quyết trong Wave 1)*
- [x] **`F-P1-01`**: Ngăn mã ghép nối tạo trước khi thu hồi khôi phục lại thiết bị đã thu hồi. *(Đã giải quyết trong Wave 1)*
- [x] **`F-P1-02` & `F-P1-03`**: Sửa lỗi đánh dấu hoàn tất trước lệnh xóa hồ sơ trẻ và race condition hủy `wipe-ack` khi tắt agent. *(Đã giải quyết trong Wave 1)*
- [x] **`F-P1-04`, `F-P1-05`, `F-P1-06`**: Loại bỏ tranh chấp khóa SQLite `BEGIN IMMEDIATE` qua Argon2id/`GET` chỉ đọc/pulse extension, dọn `v1_device_tokens` hết hạn & giới hạn `delivery_digests`, và đồng bộ múi giờ/trạng thái chu kỳ báo cáo. *(Đã giải quyết trong Wave 2)*
- [x] **`F-P1-07`**: Khôi phục `pytest` xanh trên `HEAD` và sử dụng nhãn trạng thái yêu cầu thân thiện với trẻ trong `child_tray.py`. *(Đã giải quyết trong Wave 1)*
- [x] **`F-P1-08` & `F-P1-09`**: Sửa lỗi mất CWD sau UAC/mở trùng wizard của `CaiDat_MayCon.bat` *(Wave 1)* và lời nhắc mật khẩu legacy vô điều kiện của `backend/serve.py` + cảnh báo lệch SAN DHCP của `setup_server.py` *(Wave 2)*.
- [x] **`F-P1-10`, `F-P1-11`, `F-P1-12`, `F-P1-16`**: Gia cố `DNSProxy` trước `OSError` TCP/UDP & CNAME gạch dưới, thêm `SvcShutdown` & hạ cấp ngoại tuyến cho `refresh_pending`, sửa lỗi đói heartbeat `503` trên khay & cách ly `conflict` outbox, và sửa xoay vòng phiên khi đăng xuất người dùng / tự động khôi phục kết nối sau khởi động lại ngoại tuyến. *(Đã giải quyết trong Wave 1–2; xác nhận trên Windows gốc trong `F-P0-05`)*
- [x] **`F-P1-13`, `F-P1-14`, `F-P1-15`**: Sửa hiển thị hạn mức `+15m` ở khay, màn hình chính trẻ khi thiếu dữ liệu, mốc thời gian/hàng đợi ngoại tuyến/`device_id` khiếu nại ở popup extension, và các lỗi polling/báo cáo 422/đăng xuất trên bảng điều khiển phụ huynh. *(Đã giải quyết trong Wave 2)*
- [ ] **`F-P0-05`**: Thực thi và ghi nhận bằng chứng nghiệm thu trên Windows 10/11 x64 (`AMD64`) gốc, Chrome + Edge, bấm giờ 1 giờ và Demo Hai Thiết Bị. *(**OPEN — Điểm Chặn Phát Hành**; bước xác minh sơ bộ Wave 4 Stage 1 trên Windows ARM64 đã hoàn thành tại `546fad2` với 460/460 `pytest` Windows, 36/36 Node, build, update, Service/DPAPI, Retention và DnsRollback đều PASS — xem `docs/windows-acceptance.md` để biết kết quả Stage 1 và quy trình bàn giao Stage 2 trên `AMD64` gốc.)*

---

## 9. Các Tác Vụ Xác Minh Thủ Công Còn Lại (Windows 10/11 x64 Gốc)

Thực hiện **sau khi** Waves 1–3 đạt 100% kiểm thử Python (`430+`) và Node (`32+`):

1. **W1 — Build `AMD64` Gốc, Cài Đặt Có Hướng Dẫn, Nâng Cấp, DPAPI & ACL:**
   - Build trên Windows 10/11 x64 (`AMD64`) gốc qua `packaging/build-windows.ps1`; kiểm tra `design-system/generate.py --check`, `OGK-Agent.exe self-check` và nội dung của `OGK-Agent-Windows.zip`.
   - Chạy cài đặt sạch qua cả `packaging/CaiDat_MayCon.bat` (nhấp đúp không quyền quản trị → UAC) và luồng tải từ `/kids/`; xác minh tệp thực thi được cài trong `C:\Program Files\OGK-Agent` với quyền Full Control cho `SYSTEM`/`Administrators` và chỉ Read/Execute cho `Users`.
   - Chạy `run-windows-acceptance.ps1 -Stage Preflight,Service,Tests` và `run-windows-block2.ps1 -Stage Acls` dưới cả tài khoản Administrator lẫn tài khoản không phải Admin `child-test` (DPAPI `LocalSystem` từ chối người dùng tương tác; `child-test` bị từ chối ghi vào `Program Files\OGK-Agent` và `ProgramData\OGK-Agent`).
   - Chạy `install-windows.ps1 -Mode Update` (kèm `-UseVersionedRelease`) trong khi dịch vụ đang chạy và xác minh không mất dữ liệu/cấu hình.
2. **W2 — DNS, SafeSearch, Miền Giáo Dục Công Khai Thực Tế & Extension Trên Chrome + Edge:**
   - Chạy `run-windows-acceptance.ps1 -Stage DNS`: xác minh `blocked_50` đạt ≥48/50 `REFUSED`, `education_20` thực tế đạt 20/20 `NOERROR`+answers, `tongdai111.vn` trả `NOERROR`+answers, toàn bộ 6 nhóm Phụ lục PASS và SafeSearch `CNAME`/`A`/`AAAA` PASS.
   - Xác minh Google & Bing SafeSearch qua cả `nslookup` LẪN duyệt web trực tiếp trên **Chrome** + **Edge**; xác minh quản lý chính sách Secure DNS và khôi phục sạch sau khi dừng, sập hoặc gỡ cài đặt.
   - Nạp `browser-extension/` trên cả **Chrome** và **Edge** đồng thời trên cùng một máy trẻ; xác minh trang chặn `blocked.html` → tự điền khiếu nại `/child/`, mốc thời gian thông báo trong popup, chặn trang cache/BFCache và tính liên tục tính giờ khi đăng xuất/hết phiên.
   - Xác minh bắt gói tin/nhật ký trực tiếp không có bất kỳ telemetry bên thứ ba nào.
3. **W3 — Bấm Giờ Vật Lý 1 Giờ, Hạn Mức, Lịch Biểu, Cảnh Báo & Lùi Đồng Hồ:**
   - Đo phiên 1 giờ liên tục + thời gian rảnh (>5 phút) + khóa màn hình đối chiếu đồng hồ bấm giờ vật lý (`sai số ≤ ±30 s/hr`).
   - Xác minh khóa hạn mức ngày 3 phút (ở 180 s), cảnh báo 10/5/1 phút + tái kích hoạt cảnh báo sau lượt cộng `+15m`, và thanh tiến trình hạn mức ngày trên ứng dụng khay phản ánh đúng `+15m`.
   - Xác minh biên lịch 7×48 khóa trong `≤ 5 s` kèm giải thích dễ đọc trước khi khóa; xác minh các lệnh khẩn `lock_now`/`unlock`/`add_15m` trong `≤ 5 s` và cập nhật chính sách trong `≤ 60 s`.
   - Chạy kiểm thử lùi đồng hồ `-3h` (`run-windows-block2.ps1 -Stage ClockTamper`) và xác nhận cả hai điều kiện: bảo toàn hạn mức **và** ghi nhận sự kiện bảo mật `clock_rollback`.
   - Xác minh ngủ/đánh thức, khởi động lại ngoại tuyến (chính sách đệm tiếp tục được xử lý đúng mà không đặt lại sai) và tính liên tục khi trẻ đăng xuất → đăng nhập lại.
4. **W4 — Định Danh Ứng Dụng, Dừng Khi Mất Hiển Thị & Các Bộ Kiểm Thử Ngoại Tuyến:**
   - Xác minh tệp thực thi đổi tên (`notepad.exe` → `game.exe`, `#game.exe`, `tròchơi.exe`) bị chặn theo SHA-256 đã đăng ký kèm giải thích hiển thị (lý do + người đặt) và không làm sập dịch vụ; xác minh hạn mức ứng dụng đổi nhiều tên & hạn mức nhóm ứng dụng dùng chung.
   - Xác minh biểu tượng khay Win32 thật (hiển thị trực tiếp & trong khay ẩn overflow), phục hồi sau khi khởi động lại Explorer và dừng trong `≤ 15 s` khi mất hiển thị mà SCM không tự khởi động lại (`failureflag 0`).
   - Thực thi bộ kiểm thử vật lý fail-open 7 ngày + khôi phục phụ huynh cục bộ và bộ kiểm thử áp lực hàng đợi 100 MiB (bao gồm gửi yêu cầu của trẻ dưới áp lực hàng đợi).
5. **W5 — Demo Thủ Công Hai Thiết Bị, Xóa Dữ Liệu Đồng Thời & Gỡ Cài Đặt Sạch:**
   - Chạy hai máy trẻ Windows 10/11 x64 gốc gắn vào cùng một hồ sơ trẻ trên máy chủ HTTPS LAN.
   - Trình diễn hạn mức dùng chung trực tuyến (2 thiết bị-giây/giây), sử dụng đồng thời khi ngoại tuyến + đối soát chính xác đúng một lần khi kết nối lại, và báo cáo + nhật ký kiểm toán nhất quán giữa phụ huynh/trẻ em.
   - Kích hoạt `"Xóa toàn bộ dữ liệu của con tôi"` với Thiết bị 1 trực tuyến và Thiết bị 2 ngoại tuyến; xác minh xóa tức thì trên máy chủ, xóa + ACK trên Thiết bị 1 trực tuyến, trạng thái chờ xóa cho Thiết bị 2, xóa + ACK khi Thiết bị 2 kết nối lại, và không hồi sinh dữ liệu từ các gói tải lên muộn.
   - Thực hiện gỡ cài đặt sạch (`OGK-Agent.exe stop` + `remove` + `CaiDat_MayCon.bat` mục 4, bao gồm cả kịch bản sau khi dừng bất thường) và xác nhận không còn dịch vụ sót lại, cài đặt DNS/DoH được khôi phục, sạch `Program Files`/`ProgramData`, và cài đặt lại sạch thành công.
