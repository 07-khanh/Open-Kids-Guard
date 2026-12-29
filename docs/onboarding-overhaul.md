# OpenGuard Kids — Cải tổ Quy trình Cài đặt & Thiết lập Ban đầu (Kế hoạch & Tiến độ)

> **Nhánh (Branch):** `feature/setup-onboarding` (tạo từ nhánh ổn định `main` tại `17b5cd2`)
> **Chính sách cô lập:** Nhánh `main`, `MMT-Report/`, cơ chế thực thi cốt lõi, các bất biến bảo mật, hợp đồng API và lược đồ SQLite được giữ nguyên không thay đổi. Mọi kiểm thử runtime đều sử dụng cơ sở dữ liệu, khóa, chứng chỉ tạm thời cô lập và cổng không mặc định (cùng ảnh chụp snapshot VM Windows trước khi kiểm thử trình cài đặt/DNS/gỡ cài đặt).

---

## 1. Quy trình Mục tiêu: Thiết lập Gia đình Máy tính-sang-Máy tính (Desktop-to-Desktop)

OpenGuard Kids chủ yếu quản lý **máy tính để bàn và laptop Windows 10/11** trong mạng LAN gia đình, được điều khiển từ máy tính để bàn/laptop của phụ huynh (Windows, macOS hoặc Linux). Quy trình thiết lập ban đầu TUYỆT ĐỐI KHÔNG bao giờ yêu cầu điện thoại thông minh hay camera ở bất kỳ bước nào.

### Trước đây vs. Mục tiêu (Luồng Desktop-to-Desktop)

```mermaid
flowchart LR
    subgraph Before["Luồng cũ (Nhiều rào cản)"]
        B1["Cài Python 3.13 + mật khẩu CLI"] --> B2["Màn hình ghép đôi ưu tiên QR (mã nằm dưới nếp gấp)"]
        B2 --> B3["Chạy thủ công PowerShell Get-FileHash + tệp .bat ASCII"]
        B3 --> B4["Biểu mẫu đơn lẻ có Interface Index / DNS"]
        B4 --> B5["Chờ chính sách 404 trong 300s -> thiết bị mồ côi/trùng lặp"]
        B5 --> B6["Đăng nhập lại riêng ở /v1-auth.html + UUID 36 ký tự"]
    end

    subgraph After["Luồng Desktop-to-Desktop mục tiêu (Giai đoạn 1–4)"]
        A1["Trình hướng dẫn GUI & Khay hệ thống Máy chủ (không cần Python trên Win)"] --> A2["Giao diện ghép đôi Desktop: LAN URL + Sao chép + Mã An toàn + SHA-256 đầy đủ + Mã 8 ký tự"]
        A2 --> A3["Trình hướng dẫn 4 bước Máy con: Khám phá LAN chỉ địa chỉ + Tự phát hiện public-trust.zip"]
        A3 --> A4["Xác thực tin cậy ngoại băng -> Ghi danh có thể khôi phục -> Tự động thăm dò Chính sách v1 1 cú nhấp"]
        A4 --> A5["Kiểm tra sức khỏe runtime 5 điểm thực tế + Mã PIN con trực tiếp + Liên kết điền sẵn ?device_id="]
    end
```

---

## 2. Các Bất biến Bảo mật & Kiến trúc

1. **Xác thực Tin cậy Ngoại băng (Out-of-Band Trust Verification):** Mã An toàn nhóm ký tự (`A1B2 · C3D4 · E5F6 · 7890`) giúp dễ đọc bằng mắt **luôn đi kèm song song** với dấu vân tay chứng chỉ SHA-256 đầy đủ 64 ký tự — tuyệt đối không thay thế nó.
2. **Tách biệt Khám phá Địa chỉ khỏi Thiết lập Tin cậy (P1 ở Giai đoạn 2):** Khám phá LAN chỉ địa chỉ chỉ cung cấp các gợi ý `https://<ip>:<port>` ứng viên (xử lý nhiều máy chủ, nhiều card mạng, AP-isolation và nhập thủ công dự phòng). Cơ chế này KHÔNG BAO GIỜ cài đặt chứng chỉ, bỏ qua xác thực hay truyền thông tin ghép đôi.
3. **Không Bỏ qua Bảo mật Âm thầm:** Không cài đặt chứng chỉ gốc CA âm thầm, không TOFU âm thầm, không bỏ qua xác thực TLS. Mọi thao tác tin cậy chứng chỉ OS cục bộ tùy chọn đều yêu cầu phụ huynh xác nhận rõ ràng SAU KHI đã xác thực SHA-256 ngoại băng và ghi lại đúng thumbprint để gỡ bỏ sạch sẽ khi gỡ cài đặt.
4. **Phân tách Đặc quyền & DPAPI:** Các trình hướng dẫn/trình cài đặt tương tác không bao giờ chạm vào `LocalCache` hay DPAPI. Các điểm kiểm tra ghi danh đang chờ (`pending-enrollment`) được lưu dưới quyền NTFS ACL chỉ dành cho `SYSTEM`/Administrators và bị xóa an toàn khi hoàn tất. `OGKAgentService` (`LocalSystem`) vẫn là chủ sở hữu khóa DPAPI duy nhất.
5. **Trung thực về Kiến trúc macOS / Windows:** Máy phát triển chính là macOS Apple Silicon (`arm64`); các quy trình chạy máy chủ trên macOS/Linux (`KhoiDong_ChaMe.sh`, `.venv`) được bảo toàn hoàn toàn, không có lệnh import chỉ dành cho Windows trong mã backend dùng chung. Các bài kiểm thử trên Windows ARM64 VM chỉ được ghi nhận là kiểm thử khói (smoke test) ARM64 — không bao giờ tuyên bố là xác minh Windows AMD64 gốc.

---

## 3. Các Cấp độ Hoàn tất Thiết lập Ban đầu

Danh sách kiểm tra trên Bảng điều khiển Phụ huynh suy xuất trạng thái hoàn toàn từ dữ liệu máy chủ trực tiếp theo từng hồ sơ trẻ và thiết bị đang chọn (cô lập đa trẻ em và đa thiết bị):

| Cấp độ | Yêu cầu cho | Trạng thái suy xuất từ |
| --- | --- | --- |
| **1. Bảo vệ cốt lõi (Core Protection)** | Giới hạn thời gian màn hình, lịch trình hàng tuần, chặn ứng dụng, lọc DNS | Có hồ sơ trẻ + Thiết bị đã ghi danh & gửi heartbeat (`last_seen`) + Đã phát hành chính sách v1 có chữ ký |
| **2. Góc của con (Child Portal)** | Trẻ xem báo cáo cá nhân, gửi yêu cầu/khiếu nại và xác thực tiện ích mở rộng | Đạt Bảo vệ cốt lõi + Đã cấu hình Mã PIN cho con 6–12 chữ số theo từng thiết bị (`has_pin`) |
| **3. Tiện ích trình duyệt (Browser Extension)** | Chặn bổ sung trang đã lưu bộ nhớ đệm & đo thời gian tên miền ở tiền cảnh | Đã cấu hình Mã PIN cho con + Tiện ích mở rộng đã kết nối từ `/child/?device_id=...` (nâng cao tùy chọn) |

---

## 4. Kế hoạch Triển khai Theo Giai đoạn & Theo dõi Tiến độ

| Giai đoạn | Ưu tiên | Hạng mục bàn giao | Trạng thái | Commit |
| --- | --- | --- | --- | --- |
| **Giai đoạn 1** | **P0** | Thiết lập Web Phụ huynh Desktop-to-Desktop (LAN URL + Sao chép + QR thu gọn tùy chọn), tự động thăm dò 3s, xác nhận chính sách ban đầu chọn sẵn bằng 1 cú nhấp, danh sách kiểm tra 3 cấp độ có thể khôi phục, hộp thoại Mã PIN con trực tiếp (có dự phòng xác thực lại ngay trong hộp thoại & thẻ liên kết điền sẵn `?device_id=`), hoàn thiện `/kids/` | **Hoàn thành & Đã xác minh** | `be536bc`, `12b3045` |
| **Giai đoạn 2** | **P0/P1** | Trình hướng dẫn Thiết lập Máy con 4 bước (`setup_wizard.py`), Khám phá LAN chỉ địa chỉ (P1), Khôi phục Ghi danh đang dang dở (`pending-enrollment.json` + làm mới access-token so với thu hồi), Kiểm tra Sức khỏe Runtime 5 điểm thực tế (`health_check.py`), Bộ dịch Lỗi tiếng Việt (`error_messages.py`), Giao diện Bảo trì/Sửa chữa/Gỡ cài đặt sạch (`maintenance_gui.py`) | **Đã triển khai & Đã chụp kiểm thử khói GUI ARM64** *(đang chờ AMD64 gốc)* | `2d79b4f` (+ gia cố trường hợp biên trong `c147caa`) |
| **Giai đoạn 3** | **P1** | Trình hướng dẫn Thiết lập Máy chủ Đồ họa 5 bước (`server_gui.py`), Bộ điều khiển Khay hệ thống Máy chủ (`server_tray.py`), Kiểm tra Trước khi Chạy an toàn về Mạng/Cổng/Tường lửa Private (`server_preflight.py`), Đóng gói Máy chủ Windows độc lập (`server_entry.py`, `windows-server.spec`, `build-server-windows.ps1`) | **Đã triển khai & Đã chụp kiểm thử khói GUI ARM64** *(đang chờ bản build AMD64 gốc)* | `c147caa` |
| **Giai đoạn 4** | **P1** | Trình cài đặt Windows Inno Setup 6 (`installer-agent.iss`, `installer-server.iss`), sửa lỗi cú pháp CMD trong `CaiDat_MayCon.bat`, đóng gói kèm `browser-extension/` + Trợ lý Thiết lập Tiện ích mở rộng (`extension_guide.py`) + `/kids/extension.zip` & `/kids/agent-setup.exe`, nâng cấp theo phiên bản an toàn khi tệp bị khóa + rollback + `-Mode Uninstall` an toàn DNS trong `install-windows.ps1`, bản build khói PyInstaller thực tế & xác minh khởi động HTTPS ngoại tuyến khi đã xóa sạch `PATH` | **Đã triển khai & Đã build kiểm thử khói ARM64** *(đang chờ biên dịch `.exe` Inno Setup & nghiệm thu AMD64 gốc)* | `f394ab5` |
| **Giai đoạn 5** | **P0 (Lỗi chặn phát hành)** | Khắc phục tận gốc các lỗi từ PR nghiệm thu Windows 10 AMD64 (`559f936`): lỗi sập khi hết hạn mức `TimeEnforcer.remaining()` (`M2`), `InterfaceIndex` card mạng Windows cũ sau khi khởi động lại ngoại tuyến (`M4`), điều kiện tranh chấp hủy `wipe-ack` khi xóa trực tuyến trong `SyncEngine` (`M5`), kiểm thử trình duyệt Edge/Chrome độc lập (`Block 1 Node`), và `ClockTamper` đo bằng đồng hồ đơn điệu (`M10`) | **Đã triển khai & Đã gia cố sau rà soát** *(đang chờ tái xác minh AMD64 gốc; cổng phát hành `F-P0-05` vẫn OPEN)* | `c82b7a3`, `635222a`, `629de68`, `fae4ce5`, `85932f3`, `f1d7b29` |
| **Giai đoạn 6** | **P0** | Đồng bộ `origin/main` (`559f936`) không phá hủy vào `feature/setup-onboarding` (`d371dc7`), biên dịch & xác minh đầu-cuối trình cài đặt Inno Setup 6 trên VM Windows 11 ARM64 (`OGK-Server-Setup-arm64.exe` & `OGK-Agent-Setup-arm64.exe`), sửa lỗi cô lập `--service-name` khi gỡ cài đặt & hoàn thiện UX trình cài đặt tiếng Việt, lưu trữ 23 ảnh chụp màn hình thực tế tại `docs/evidence/onboarding-screenshots/`, và chuẩn bị bàn giao tái lập cho AMD64 gốc | **Bản Ứng viên Phát hành Sẵn sàng Nghiệm thu AMD64 Gốc** *(cổng `F-P0-05` vẫn OPEN)* | `d371dc7`, *(commit cuối Giai đoạn 6)* |
| **Giai đoạn 7** | **P1** | Hợp nhất `feature/setup-onboarding` vào `main` và đồng bộ `MMT-Report` | Đang chờ *(không bắt đầu trước khi cổng Giai đoạn 6 đóng)* | — |
| **Hoãn lại (Sau phát hành)** | **P2/P3** | Tùy chọn: gói Máy chủ macOS `.app`, phát hành lên Chrome Web Store / Edge Add-ons, ký mã Authenticode | Hoãn lại | — |

---

## 5. Tiêu chí Nghiệm thu (Desktop-to-Desktop)

1. **Không Yêu cầu Điện thoại / Camera:** Phụ huynh cấu hình cả Máy tính Phụ huynh và Máy tính Windows của Con chỉ bằng LAN URL, liên kết có thể sao chép, khám phá chỉ địa chỉ, xác thực ngoại băng bằng Mã An toàn + SHA-256 đầy đủ và mã ghép đôi 8 ký tự.
2. **Không Bế tắc 300s & Không Thiết bị Mồ côi:** Các gián đoạn ở Máy tính Phụ huynh (tải lại/đóng trình duyệt) hoặc Máy tính của Con (mất mạng, đóng trình hướng dẫn, hết thời gian chờ, khởi động lại Windows) đều khôi phục sạch sẽ từ trạng thái thực tế mà không tạo thiết bị trùng lặp.
3. **Bằng chứng Sức khỏe Runtime Thực tế:** Quá trình kiểm tra sức khỏe thăm dò trực tiếp trạng thái dịch vụ Windows (`LocalSystem`), kết nối máy chủ đã xác thực, chính sách có chữ ký hợp lệ, phân giải DNS cục bộ `127.0.0.1:53` và ứng dụng khay hệ thống hiển thị — báo cáo trung thực các trạng thái `Đạt` / `Đang chờ` / `Chưa xác minh` / `Lỗi`.
4. **Nâng cấp & Gỡ cài đặt Sạch sẽ:** Việc nâng cấp khi `servicemanager.pyd` đang bị khóa thành công thông qua thư mục phát hành theo phiên bản; gỡ cài đặt khôi phục DNS và chính sách DoH của Chrome/Edge thông qua `SettingsTransaction.restore()`.

---

## 6. Nhật ký Xác minh Theo Giai đoạn

### Mốc kiểm tra Giai đoạn 1 (`be536bc` + Cải tiến UX Desktop-to-Desktop)
- **Các thay đổi chính:**
  - Loại bỏ QR khỏi luồng ghép đôi chính (đưa vào mục thu gọn tùy chọn `<details id="binding-qr-optional">`), ưu tiên hiển thị LAN URL tải xuống + nút Sao chép + Mã An toàn + SHA-256 đầy đủ + mã ghép đôi ở vùng dễ thấy phía trên.
  - Thêm 3 thẻ cấp độ hoàn tất rõ ràng (`Bảo vệ cốt lõi`, `Góc của con`, `Tiện ích trình duyệt`) và xác minh tính cô lập trạng thái đa trẻ em/đa thiết bị.
  - Thêm tự động thăm dò 3s, xác nhận chính sách ban đầu chọn sẵn bằng 1 cú nhấp, hộp thoại Mã PIN con trực tiếp kèm dự phòng xác thực lại tự động ngay trong hộp thoại, và hoàn thiện `/kids/`.
- **Kết quả Kiểm thử Tự động Đầy đủ (Mốc Giai đoạn 1):**
  - `design-system/generate.py --check`: **PASS** (13 tệp)
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*lý do bỏ qua:* `browser_child_login.test.cjs` khởi chạy trình duyệt headless bị môi trường kiểm thử chặn)
  - Toàn bộ bộ `pytest` (463 kiểm thử): **462 passed, 0 failed, 1 skipped** (*lý do bỏ qua:* `backend/tests/test_agent_provisioning.py:878` — máy chủ macOS chưa cài `pwsh`/`powershell`; kiểm tra cú pháp AST Windows vẫn là bài kiểm tra trên Windows)
- **Đã xác minh Máy chủ & VM Khả dụng:** Máy phát triển chính là macOS Apple Silicon (`arm64`) có cài `UTM.app` (chỉ phù hợp kiểm thử khói Windows ARM64; xác minh Windows AMD64 gốc yêu cầu một máy x64 riêng).
- **Phạm vi Xác minh:** Toàn bộ bộ kiểm thử Python + Node + xác minh trực quan trên webview cục bộ với mô phỏng ghi danh máy con (KHÔNG phải xác minh Windows x64 gốc).
- **Hạn chế Còn lại:** Ghi danh có thể khôi phục phía máy con, khám phá LAN chỉ địa chỉ, kiểm tra sức khỏe runtime 5 điểm thực tế và GUI Bảo trì được triển khai ở Giai đoạn 2; trình cài đặt Windows gốc ở Giai đoạn 3–4.

### Mốc kiểm tra Giai đoạn 2 (Trình hướng dẫn Máy con 4 bước, Khám phá LAN chỉ địa chỉ, Ghi danh có thể khôi phục, Kiểm tra Sức khỏe Thực tế & GUI Bảo trì)
- **Các thay đổi chính:**
  - `shared/lan_discovery_v1.py` & `backend/app/bootstrap.py`: Thêm khám phá LAN HTTPS chỉ địa chỉ trên UDP `8890` (`ogk-v1-https`) hỗ trợ nhiều máy chủ, nhiều card mạng, dự phòng AP-isolation và ranh giới nghiêm ngặt `trusted=False` (không bao giờ thiết lập tin cậy hay gửi thông tin xác thực).
  - `agent/enroll.py`: Thêm điểm kiểm tra `pending-enrollment.json` được bảo vệ ngay sau `POST /api/v1/enroll`, các hàm `inspect_enrollment_state()`, `resume_pending_enrollment()`, `cancel_pending_enrollment()`, `PendingPolicyError` và `EnrollmentRevokedError` — khôi phục sạch sẽ sau khi hết thời gian chờ chính sách, rớt mạng, khởi động lại trình hướng dẫn và khởi động lại Windows mà không tạo thiết bị mồ côi hoặc trùng lặp.
  - `agent/setup_wizard.py`: Thiết kế lại thành trình cài đặt desktop 4 bước quen thuộc (`1. Kết nối máy chủ` → `2. Xác thực chứng chỉ` → `3. Ghép đôi thiết bị` → `4. Kiểm tra sức khỏe`), ẩn `Interface Index` & `DNS mạng LAN` trong ngăn Cài đặt Nâng cao thu gọn, tự động phát hiện `public-trust.zip`, hiển thị Mã An toàn nhóm ký tự song song với SHA-256 đầy đủ 64 ký tự, và bổ sung bước tin cậy chứng chỉ Windows cục bộ có xác nhận rõ ràng của phụ huynh kèm theo dõi vòng đời thumbprint đã ghi nhận.
  - `agent/health_check.py`: Triển khai xác minh runtime 5 điểm thực tế (dịch vụ Windows SCM `LocalSystem`, kết nối TLS ghim CA+SPKI + `cache.key`, chính sách có chữ ký + IPC `127.0.0.1:8765`, thăm dò UDP DNS trực tiếp tới `127.0.0.1:53`, và tiến trình khay `--companion` trong phiên người dùng) cùng xuất chẩn đoán đã ẩn thông tin nhạy cảm (`sanitize_diagnostic_text`).
  - `agent/error_messages.py`: Bộ dịch lỗi tiếng Việt có hướng dẫn hành động, giữ nguyên chi tiết kỹ thuật đã ẩn thông tin nhạy cảm.
  - `agent/maintenance_gui.py` + `agent/bundle_entry.py` + `agent/bundle_check.py` + `packaging/windows-agent.spec`: Công cụ Bảo trì, Sửa chữa & Gỡ cài đặt sạch trên desktop đảm bảo gọi `SettingsTransaction.restore()` để khôi phục DNS/DoH và dọn sạch thumbprint chứng chỉ đã ghi nhận.
- **Kết quả Kiểm thử Tự động Đầy đủ (Mốc Giai đoạn 2):**
  - `design-system/generate.py --check`: **PASS** (13 tệp)
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*lý do bỏ qua:* `browser_child_login.test.cjs` khởi chạy trình duyệt headless bị môi trường kiểm thử chặn)
  - Toàn bộ bộ `pytest` (470 kiểm thử): **469 passed, 0 failed, 1 skipped** (461 passed trong sandbox + 8 kiểm thử loopback-socket passed ngoài sandbox; *lý do bỏ qua:* `backend/tests/test_agent_provisioning.py:878` — chưa cài `pwsh`/`powershell` trên máy chủ macOS, kiểm tra cú pháp AST Windows vẫn thực hiện trên Windows)
  - Kiểm thử khói Tkinter GUI trực tiếp: Cả 4 bước trình hướng dẫn (`780×650`) và GUI Bảo trì (`740×620`) đều khởi tạo và hiển thị sạch sẽ, không lỗi design-token hay lỗi an toàn luồng Tk.
- **Phạm vi Xác minh & Hạn chế Còn lại:**
  - Đã xác minh thông qua toàn bộ bộ hồi quy tự động Python + Node + khởi tạo Tkinter trực tiếp trên macOS.
  - Lệnh CLI `screencapture` trên macOS bị chặn bởi quyền TCC Screen Recording (`could not create image from rect`), vì vậy ảnh chụp màn hình bitmap của trình hướng dẫn Tkinter nên được chụp khi kiểm tra tương tác trên macOS hoặc bên trong VM Windows UTM ARM64.
  - Xác minh runtime thực tế đối với Windows SCM, LocalSystem DPAPI, `certutil`, `127.0.0.1:53` DNS proxy và gỡ cài đặt sạch vẫn chờ thực hiện trên VM Windows ARM64 (kiểm thử khói) và máy Windows AMD64 gốc (nghiệm thu phát hành).
- **Bước tiếp theo:** Giai đoạn 3 (Trình hướng dẫn Thiết lập Máy chủ Đồ họa, Bộ điều khiển Khay hệ thống, Trợ giúp Tường lửa Mạng Private & Đóng gói Máy chủ Windows độc lập).

### Mốc kiểm tra Giai đoạn 3 (Gia cố Trường hợp Biên Giai đoạn 2 + Trình hướng dẫn Thiết lập Máy chủ, Bộ điều khiển Khay hệ thống & Đóng gói Độc lập)
- **Các Trường hợp Biên Bảo mật & Khôi phục Giai đoạn 2 Đã Gia cố (`backend/tests/test_phase2_edge_cases.py`):**
  - Hết hạn `access_token` thông thường (HTTP 401) trong lúc tạm dừng thiết lập nay sẽ gọi `POST /api/v1/auth/refresh`, xoay vòng và lưu token mới vào `pending-enrollment.json`, rồi tiếp tục sạch sẽ; nếu thực sự bị thu hồi (refresh cũng trả về 401), hệ thống dọn điểm kiểm tra và ném ra `EnrollmentRevokedError`.
  - Mất phản hồi / sập ứng dụng trước khi ghi điểm kiểm tra được khôi phục sạch sẽ thông qua thao tác phụ huynh ghép đôi lại (`POST /api/v1/devices/{id}/pairing`) dùng lại đúng device ID cũ (không tạo bản trùng).
  - Các chứng chỉ tồn tại từ trước (`certutil -verifystore Root`) và chứng chỉ dùng chung với `OGK-Server` cục bộ được bảo toàn khi gỡ cài đặt.
  - Khôi phục DNS thất bại/một phần vẫn giữ nguyên `dns-settings-journal.json` và ngăn việc xóa sớm thư mục dữ liệu.
  - Đã xác minh lệnh gọi ACL `WindowsProtectedFiles` khi tạo điểm kiểm tra trên Windows và các cơ chế chống báo dương tính giả trong kiểm tra sức khỏe.
- **Các Thành phần Triển khai ở Giai đoạn 3:**
  - `backend/app/settings.py` & `backend/app/services/binding.py`: Tra cứu tài nguyên tương thích PyInstaller (`sys._MEIPASS`) và gói cài đặt đã dàn sẵn (không còn đường dẫn cứng của lập trình viên; bảo toàn quy trình chạy từ mã nguồn trên macOS/Linux).
  - `backend/scripts/server_preflight.py`: Thăm dò xung đột cổng an toàn trên `127.0.0.1` (không bao giờ tắt tiến trình không liên quan hay kích hoạt hộp thoại Windows Firewall sớm), phát hiện đa card mạng & chỉ có loopback, thăm dò khám phá UDP `8890`, cảnh báo sai lệch TLS SAN, trợ giúp tường lửa Windows ít đặc quyền chỉ cho mạng Private (`profile=private`, cần đồng ý rõ ràng), tự khởi động HKCU theo người dùng, và thống kê SQLite chỉ đọc.
  - `backend/scripts/server_gui.py`: Trình hướng dẫn Thiết lập Máy chủ Đồ họa 5 bước (Kiểm tra tiền khởi chạy & bảo toàn bản cài sẵn → Tài khoản phụ huynh → Mạng LAN & tường lửa Private → HTTPS & Mã An toàn + SHA-256 đầy đủ + tin cậy trình duyệt `CurrentUser\Root` rõ ràng → Xác minh khởi động TLS thực tế & bàn giao cho Khay hệ thống).
  - `backend/scripts/server_tray.py`: `ManagedServerProcess` (Khởi động/Dừng/Khởi động lại + xác minh sẵn sàng TLS thực tế) + Biểu tượng Khay Win32 gốc & Cửa sổ Điều khiển Desktop (đóng cửa sổ chỉ thu nhỏ xuống khay mà không dừng máy chủ; yêu cầu xác nhận rõ ràng để dừng & thoát; xuất chẩn đoán đã ẩn thông tin nhạy cảm).
  - `backend/server_entry.py`, `packaging/windows-server.spec`, `packaging/build-server-windows.ps1`: Máy chủ Windows độc lập `OGK-Server.exe` (`--onedir`, `upx=False`, `--self-check` ngoại tuyến, gắn nhãn kiến trúc rõ ràng `AMD64` so với `ARM64` `[WARN-NON-X64]`).
- **Ma trận Xác minh (Phân tách Nghiêm ngặt theo Nền tảng):**
  - **Bộ Hồi quy Tự động (macOS arm64):** `design-system/generate.py --check` (**13/13 PASS**); toàn bộ bộ Node (**36 passed, 0 failed, 1 skipped** — trình duyệt headless bị sandbox chặn); toàn bộ bộ Python `pytest` gồm 479 kiểm thử (**478 passed, 0 failed, 1 skipped** — 470 passed trong sandbox + 8 kiểm thử loopback socket thực tế passed ngoài sandbox; 1 skip: `test_agent_provisioning.py:878` không có `pwsh` trên macOS).
  - **Vòng đời HTTPS Quản lý Trực tiếp (macOS arm64):** Đã xác minh `ManagedServerProcess` khởi động → bắt tay TLS 1.2+ → khởi động lại → dừng trên trạng thái tạm thời cô lập.
  - **Chụp Kiểm thử Khói Desktop Tương tác trên VM Windows 11 ARM64 (`ogk-utm`, `ARM64`, Session 1):** Đã chụp ảnh màn hình desktop Windows 11 thực tế của Trình hướng dẫn Máy con Bước 1–4, GUI Bảo trì, Trình hướng dẫn Máy chủ Bước 1–5 và Bộ điều khiển Khay Máy chủ; kiểm tra trực quan đã phát hiện & sửa lỗi hộp thoại Windows Firewall bật sớm do thăm dò `0.0.0.0` (đã chuyển sang thăm dò `127.0.0.1`) và thiếu biến thể nút `'danger'` trong `agent/ui_theme.py`.
  - **Xác minh Windows 10/11 AMD64 Gốc:** **PENDING** (yêu cầu bản build & chạy nghiệm thu trên máy x64 gốc; bằng chứng kiểm thử khói trên VM ARM64 KHÔNG được tính là nghiệm thu AMD64 gốc).

### Mốc kiểm tra Giai đoạn 4 (Trình cài đặt Windows Inno Setup, Tiện ích Mở rộng Đóng gói Kèm, Sửa lỗi `CaiDat_MayCon.bat`, Rollback An toàn Khóa & Bản Build Khói Đóng băng)
- **Các thay đổi chính:**
  - `packaging/CaiDat_MayCon.bat`: Sửa CẢ HAI lỗi `cmd.exe` do thành viên nhóm báo cáo trên Windows 10 AMD64:
    - Thoát ký tự `&` (`^&`) ở tiêu đề (`Cai Dat ^& Quan Ly May Con`), loại bỏ lỗi `'Quan' is not recognized`.
    - Loại bỏ ký tự `)` chưa được thoát bên trong các khối `if not "%errorlevel%"=="0" (...)`, loại bỏ lỗi `. was unexpected at this time.`.
    - Cập nhật menu dự phòng để truyền `-UseVersionedRelease` khi cập nhật, mở `OGK-Agent.exe health-check` / `maintenance`, và chạy `-Mode Uninstall` khi gỡ cài đặt sạch.
  - `packaging/installer-agent.iss` & `packaging/installer-server.iss`: Bổ sung trình cài đặt Inno Setup 6 mã hóa UTF-8-BOM với giao diện tiếng Việt tích hợp sẵn (`compiler:Default.isl` — biên dịch sạch trên Inno Setup 6 tiêu chuẩn không cần tải tệp `.isl` ngoài), đăng ký trong Apps & Features, lối tắt Start Menu và tự động mở ứng dụng sau cài đặt:
    - `OGK-Agent-Setup-<arch>.exe`: Yêu cầu quyền Admin UAC (`PrivilegesRequired=admin`), giải nén gói đóng băng vào `{tmp}` và ủy quyền cho `install-windows.ps1 -Mode Auto -UseVersionedRelease -SkipWizard`, khởi chạy `OGK-Agent.exe setup` ở lần cài mới, và chạy `install-windows.ps1 -Mode Uninstall -KeepInstallDir` khi gỡ cài đặt (hỏi trước khi xóa `%ProgramData%\OGK-Agent` và hiện cảnh báo nếu mã thoát `2` cho biết khôi phục DNS chưa hoàn tất).
    - `OGK-Server-Setup-<arch>.exe`: Cài theo người dùng (`PrivilegesRequired=lowest`, `PrivilegesRequiredOverridesAllowed=dialog`), cài vào `{localappdata}\Programs\OGK-Server`, bảo toàn `%LOCALAPPDATA%\OGK-Server` khi nâng cấp, dọn tự khởi động HKCU khi gỡ cài đặt, và hỏi xác nhận rõ ràng trước khi xóa dữ liệu gia đình.
  - `packaging/install-windows.ps1`: Thêm `-Mode Uninstall` (`--headless-uninstall` + bảo toàn nhật ký khi mã thoát `2`), `-RemoveData`, `-KeepInstallDir` (để chung sống với trình gỡ cài đặt Inno Setup), `-DisableVersionedRelease` (biến phát hành theo phiên bản an toàn khóa thành tự động khi cập nhật bị khóa trong khi vẫn giữ `-UseVersionedRelease` và `-PrepareRebootOnLock`), `/XF unins*.exe unins*.dat active-release.txt /XD scripts releases` để `robocopy /MIR` không bao giờ xóa trình gỡ cài đặt của Inno Setup hay `scripts\`, và tự động rollback các thư mục phát hành theo phiên bản bị lỗi.
  - `agent/extension_guide.py`, `agent/bundle_entry.py`, `agent/bundle_check.py`, `agent/setup_wizard.py`, `agent/maintenance_gui.py`: Thêm Trợ lý Thiết lập Tiện ích Trình duyệt Chrome/Edge 6 bước (`OGK-Agent.exe extension-guide`), liên kết từ Bước 4 Trình hướng dẫn Thiết lập, GUI Bảo trì và Start Menu; thêm cờ CLI `--headless-uninstall` / `--remove-data` vào `maintenance_gui.py`.
  - `packaging/windows-agent.spec`, `packaging/windows-server.spec`, `backend/app/services/binding.py`, `backend/app/kids_app.py`: Đóng gói kèm `browser-extension/` (loại trừ `tests/`) vào cả hai gói đóng băng (`extension/` trong Agent, `browser-extension/` trong Server), bổ sung `/kids/extension.zip` (ZIP tất định), `/kids/agent-setup.exe` (tệp tải `.exe` chính kèm dự phòng `OGK-Agent-Windows.zip`), và đưa cả hai vào `/kids/SHA256SUMS.txt`.
  - `packaging/build-windows.ps1` & `packaging/build-server-windows.ps1`: Thêm tự động phát hiện/biên dịch `ISCC.exe` (`-RequireInstaller` tùy chọn), `self-check --no-tk` ngoại tuyến, siêu dữ liệu `*-build-info.json`, và phát hiện trung thực máy chủ ARM64 qua `Win32_OperatingSystem.OSArchitecture` (phát cảnh báo `[WARN-NON-X64]` ngay cả khi chạy từ tiến trình Python giả lập x64 trên Windows 11 ARM64).
- **Kết quả Bộ Hồi quy Tự động (Mốc Giai đoạn 4):**
  - `design-system/generate.py --check`: **13/13 tệp cập nhật (PASS)**
  - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*lý do bỏ qua:* `browser_child_login.test.cjs` trình duyệt headless bị sandbox macOS chặn)
  - Toàn bộ bộ `pytest` (487 kiểm thử, gồm 8 kiểm thử Giai đoạn 4 mới trong `backend/tests/test_phase4_packaging.py`): **486 passed, 0 failed, 1 skipped** (478 passed trong sandbox + 8 kiểm thử loopback socket thực tế passed ngoài sandbox; *lý do bỏ qua:* `backend/tests/test_agent_provisioning.py:878` — chưa cài `pwsh` trên máy chủ macOS, đã được bù bằng xác minh AST PowerShell trực tiếp trên Windows bên dưới)
- **Bản Build Khói & Xác minh Thực tế trên VM Windows 11 ARM64 (`ogk-utm`, `WIN-PVDT5LE5C5D`, Windows 11 10.0.26300 ARM64 chạy x64 CPython 3.13.17 + PyInstaller 6.16.0 qua giả lập Prism):**
  - **Kiểm tra Cú pháp AST PowerShell 5.1:** **6/6 PASS** (`build-server-windows.ps1`, `build-windows.ps1`, `install-windows.ps1`, `run-windows-acceptance.ps1`, `run-windows-block2.ps1`, `update-windows.ps1`).
  - **Kiểm thử Trực tiếp `CaiDat_MayCon.bat` trên `cmd.exe`:** **PASS** (mã thoát `0` khi chọn thoát menu `[6]`, không còn `'Quan' is not recognized`, không còn `. was unexpected at this time.`).
  - **Các Tạo phẩm Khói Đã Build (cô lập tại `C:\Temp\ogk-p4-build`, đã dọn sau xác minh; `ISCC.exe` CHƯA cài trên `ogk-utm`):**

| Tạo phẩm | PE Mục tiêu / OS Máy build | Kích thước | SHA-256 | Trạng thái Xác minh |
| --- | --- | --- | --- | --- |
| `OGK-Agent\OGK-Agent.exe` (thư mục `--onedir`: 57.15 MB) | x64 PE trên VM ARM64 (Prism) | 10,740,496 B (10.24 MB) | `7b8ab4248e82c60b02601afd29793ba085702ea7e7c4972ea44074a770664a41` | `self-check --no-tk` PASS; đã xác minh `_internal\extension\manifest.json` (chỉ kiểm thử khói VM ARM64) |
| `OGK-Agent-Windows.zip` | x64 PE trên VM ARM64 (Prism) | 29,269,469 B (27.91 MB) | `0c5b9f6750efad777816e412780c3926d488c3dde59f9b61bc6bc0616b340e58` | Đóng gói kèm `CaiDat_MayCon.bat` đã sửa + `install-windows.ps1` (chỉ kiểm thử khói VM ARM64) |
| `OGK-Server\OGK-Server.exe` (thư mục `--onedir`: 92.70 MB) | x64 PE trên VM ARM64 (Prism) | 14,691,917 B (14.01 MB) | `3a0cfa3f96112e121586bcaab44b6d80fecbb420e2987b4c4eb6b665f5f1ec3b` | `--self-check --no-tk` PASS (24 mô-đun, `parent_app`/`child_app`/`assets`, Argon2id, PSL); đã xác minh `_internal\browser-extension\manifest.json` + gói `packages\OGK-Agent-Windows.zip` |
| `OGK-Server-Windows-x64.zip` *(build trên máy chủ ARM64)* | x64 PE trên VM ARM64 (Prism) | 63,319,712 B (60.39 MB) | `8ecab5af63faafb5aaa7d1f39552f57f7200e7f4c03ac2b3b1ec81ed92f62fca` | Đã xác minh khởi động ngoại tuyến khi xóa sạch `PATH` (chỉ kiểm thử khói VM ARM64 — **KHÔNG** phải bản build phát hành AMD64 gốc) |
| `OGK-Agent-Setup-x64.exe` / `OGK-Server-Setup-x64.exe` | AMD64 gốc (Inno Setup 6) | *Đang chờ* | *Đang chờ* | **CHƯA BIÊN DỊCH** (`ISCC.exe` chưa cài trên `ogk-utm`; yêu cầu build trên Windows AMD64 gốc có Inno Setup 6) |

  - **Kiểm thử Khởi động Ngoại tuyến với `PATH` Tối giản (`PATH=C:\Windows\System32;C:\Windows`, KHÔNG có Python trong PATH):** Tệp đóng băng `OGK-Server.exe --serve` khởi động sạch sẽ với thư mục trạng thái tạm thời cô lập và phục vụ HTTPS TLS 1.2+ trả về HTTP 200 trên `/parent/` (46,293 B), `/kids/` (4,193 B), `/kids/agent-windows.zip` (29,269,469 B), `/kids/extension.zip` (31,950 B), và `/kids/SHA256SUMS.txt` (888 B).
  - **Ảnh Chụp Màn hình Desktop Tương tác Windows 11 Được Lưu giữ (tổng 14 ảnh trong tạo phẩm hội thoại `win_arm64_screenshots/`):**
    - 11 ảnh chụp Giai đoạn 2/3 hiện có được giữ nguyên (`win_child_step1_server.png`..`win_child_step4_health.png`, `win_child_maintenance.png`, `win_server_step1_preflight.png`..`win_server_step5_ready.png`, `win_server_tray.png`).
    - 3 ảnh chụp `PrintWindow` Giai đoạn 4 mới đã kiểm tra trực quan: `win_p4_extension_guide.png` (trợ lý Chrome/Edge 6 bước), `win_p4_maintenance_updated.png` (bảng sức khỏe 5 điểm trực tiếp + nút gỡ cài đặt đỏ + nút Trợ lý Tiện ích), `win_p4_server_wizard_frozen.png` (Bước 1 Kiểm tra tiền khởi chạy với đủ 4 thẻ xanh `Đạt` và không có hộp thoại Windows Firewall bật sớm).
- **Các Lỗi Chặn Phát hành Còn lại (Chuyển sang Giai đoạn 5 / Giai đoạn 6 — KHÔNG Sửa trong Giai đoạn 4):**
  1. **Nghiêm trọng (`agent/enforcement_worker.py:245`):** `AttributeError: TimeEnforcer has no attribute remaining` khi hết hạn mức sử dụng trong ngày (lỗi chặn nghiệm thu Windows 10 AMD64).
  2. **Nghiêm trọng (`agent/dns_settings.py`):** Lỗi khởi động lại ngoại tuyến khi Windows cấp lại Interface Index của card mạng (ví dụ `12 -> 13`), tạo ảnh chụp DNS PowerShell rỗng và khiến dịch vụ khởi động thất bại.
  3. **Xác minh AMD64 Gốc Chưa Hoàn tất:** Lỗi kiểm thử Edge mặc định (so với Chrome 36/36), kiểm tra bằng tuyệt đối khi lùi đồng hồ, kiểm tra dự phòng/khởi động lại/cache/miễn trừ của tiện ích mở rộng, đo thực tế 1 giờ vật lý, hạn mức đồng thời 2 thiết bị & đối soát ngoại tuyến, và xác nhận xóa trễ mà không cần khởi động lại thủ công.
  4. **Biên dịch Inno Setup trên Windows AMD64 Gốc & Ảnh chụp Cài đặt/Nâng cấp/Gỡ cài đặt:** Biên dịch `OGK-Agent-Setup-x64.exe` và `OGK-Server-Setup-x64.exe` bằng Inno Setup 6 (`ISCC.exe`) trên máy Windows 10/11 AMD64 gốc và chụp ảnh trình hướng dẫn cài đặt, UAC, thanh tiến trình, Apps & Features, sửa chữa và gỡ cài đặt (xem mục bàn giao Phần 8 bên dưới).

### Mốc kiểm tra Giai đoạn 5 (Khắc phục Tận gốc Báo cáo Nghiệm thu Windows AMD64 `559f936`)
- **Chiến lược Tích hợp Nhánh:** Nhánh `main` cục bộ (`17b5cd2`) và `origin/main` (`559f936`, chỉ thêm 37 dòng duy nhất vào `docs/windows-acceptance.md`) được giữ nguyên chưa hợp nhất. Mọi bản sửa lỗi runtime Giai đoạn 5 đều được commit độc lập, có thể cherry-pick trên `feature/setup-onboarding` mà không rebase hay viết lại Giai đoạn 1–4 (`be536bc`..`f394ab5`).
- **Nguyên nhân Gốc Đã Chẩn đoán & Khắc phục (4 Commit Độc lập):**
  1. **`c82b7a3` — Lỗi sập khi Hết Hạn mức M2 (`AttributeError: TimeEnforcer has no attribute remaining` tại `agent/enforcement_worker.py:245`):**
     - *Nguyên nhân gốc:* `EnforcementWorker.step()` kiểm tra lại `self.counter.remaining() > 0` sau `pre_lock_delay` (3.0 s trong `AgentService`) phòng trường hợp `+15m` đến giữa lúc chờ, nhưng `TimeEnforcer` chỉ tính `remaining` bên trong `_tick_locked()` và chưa bao giờ cung cấp phương thức `.remaining()` (bị bỏ sót ở unit test vì mặc định dùng `pre_lock_delay=0.0`).
     - *Khắc phục:* Thêm `TimeEnforcer.remaining()` an toàn luồng (dùng chung `_remaining_locked()` với `_tick_locked()`, tôn trọng `remaining_override()`). Thêm kiểm thử hồi quy trong `backend/tests/test_phase5_windows_fixes.py` bao phủ khóa hết hạn mức với `pre_lock_delay > 0`, hủy khóa khi nhận `+15m` giữa chừng + nạp lại cảnh báo, và khóa biên lịch trình + `schedule_override` giữa chừng.
  2. **`635222a` — Lỗi sập Khởi động lại Ngoại tuyến M4 khi `InterfaceIndex` Card mạng Windows Đổi (`12 -> 13`):**
     - *Nguyên nhân gốc:* Windows không đảm bảo giữ nguyên `ifIndex` qua các lần khởi động lại (trong khi `InterfaceGuid` và `Name` vẫn bền vững ngay cả khi `Status == Disconnected`). `WindowsDNSDriver.snapshot()` chỉ truy vấn `ifIndex` dạng số đã lưu, bị sập với `JSONDecodeError` khi PowerShell trả về rỗng, và `restore()` không ánh xạ lại chỉ số bị dịch chuyển từ nhật ký sau khởi động lại đột ngột.
     - *Khắc phục:* Thêm `inspect_windows_adapters()` và phân giải danh tính card mạng 3 tầng trong `agent/dns_settings.py` (Tầng 1: `InterfaceGuid`, Tầng 2: `Name`, Tầng 3: dự phòng card vật lý phi ảo cho cấu hình cũ `17b5cd2` thiếu GUID/Name đã lưu, đóng an toàn với `RuntimeError` nếu không có card nào). Ghi nhận `interface_adapters` trong quá trình ghi danh Windows (`agent/enroll.py`), lưu bền vững `adapter_identity` vào `LocalCache` qua `agent/service_cli.py`, và bổ sung dự phòng GUID/Name vào `WindowsDNSDriver.restore()` cùng `agent/maintenance_gui.py`.
  3. **`629de68` — Xóa Trực tuyến M5 Yêu cầu Khởi động lại Dịch vụ Thủ công trên Thiết bị A:**
     - *Nguyên nhân gốc:* `SyncEngine.deletion_check()` và `_deliver()` đặt `self.wiped = True` *trước khi* `await` lệnh `POST commands/wipe-ack`. Trong khi yêu cầu HTTP nhường luồng cho vòng lặp asyncio, các vòng lặp song song (`browser_loop`, `outbox_loop`, `websocket_loop`) thấy `while not self.wiped:` thoát, kích hoạt cơ chế dọn dẹp `asyncio.wait(..., FIRST_COMPLETED)` của `AgentService.run()` và hủy ngang yêu cầu `POST commands/wipe-ack` đang chạy — khiến `wipe_token` còn kẹt trong SQLite cho đến khi khởi động lại dịch vụ thủ công để thử lại.
     - *Khắc phục:* Thêm cờ `self._wiping` để các vòng lặp song song nhường gọn trong khi `POST commands/wipe-ack` thực thi (kèm cơ chế thử lại giới hạn 3 lần khi lỗi mạng tạm thời), chỉ đặt `self.wiped = True` trong khối `finally:` ngay cùng lúc với `on_wipe_complete()`.
  4. **`fae4ce5` — Lỗi Khởi chạy Edge trong Block 1 Windows Node (`Browser exited early (0)`) & Làm rõ Lùi đồng hồ M10:**
     - *Nguyên nhân gốc (Edge):* `frontend-tests/browser_child_login.test.cjs` chỉ khởi chạy ứng viên Windows đầu tiên (`msedge.exe`) với `--headless=new` mà không tắt Edge Startup Boost / Sidebar / extensions và không chuyển dự phòng sang `--headless` hoặc Chrome đã cài khi Edge thoát sớm với mã `0`.
     - *Nguyên nhân gốc (M10 Lùi đồng hồ):* `653 s` trước so với `664 s` sau khi nghỉ 12 s (`+11 s`) là `TimeEnforcer` hoạt động đúng thiết kế — đồng hồ đơn điệu ghi nhận hợp lệ 11 s thời gian desktop hoạt động thực tế trong khi bác bỏ cả cú nhảy lùi `-3h` (không cộng lại hạn mức) lẫn cú nhảy khôi phục `+3h` (không tăng vọt `+10,800s`).
     - *Khắc phục:* Gia cố cờ headless cho Edge/Chrome (`--disable-extensions`, `--disable-background-networking`, `--disable-sync`, `--no-service-autorun`, `--disable-features=msEdgeSidebarV2,msHubApps,StartupBoost`), thêm biến ghi đè `OGK_TEST_BROWSER` + dự phòng `--headless` / trình duyệt tiếp theo, và giới hạn `ClockTamper` trong `packaging/run-windows-block2.ps1` để xác minh `usedAfter >= usedBefore` VÀ `usedAfter - usedBefore <= 60`.
- **Kết quả Kiểm thử Hồi quy Tự động & Xác minh trên VM Windows 11 ARM64:**
  - **Toàn bộ bộ tự động trên macOS `arm64`:**
    - `design-system/generate.py --check`: **13/13 PASS**
    - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`: **36 passed, 0 failed, 1 skipped** (*bỏ qua:* trình duyệt headless bị sandbox macOS chặn)
    - Toàn bộ bộ `pytest` (495 kiểm thử, gồm 8 kiểm thử mới trong `backend/tests/test_phase5_windows_fixes.py`): **494 passed, 0 failed, 1 skipped** (486 trong sandbox + 8 kiểm thử loopback-socket thực tế ngoài sandbox; *bỏ qua:* `test_agent_provisioning.py:878` không có `pwsh` trên macOS)
  - **VM Windows 11 ARM64 Trực tiếp (`ogk-utm`, giả lập Prism x64 — CHỈ là xác minh khói, KHÔNG phải nghiệm thu AMD64 gốc):**
    - Kiểm tra AST PowerShell 5.1: **6/6 PASS** trên tất cả `packaging/*.ps1`
    - Khôi phục chỉ số cũ chỉ đọc của `WindowsDNSDriver` trên `Get-NetAdapter` Windows thực tế: **PASS** (Tầng 1 GUID `9999 -> 8` và Tầng 3 Legacy `9999 -> 8`, không có `JSONDecodeError`)
    - Windows Python 3.13.17 `pytest backend/tests/test_phase5_windows_fixes.py`: **8 passed, 0 failed** (1.15 s)
    - Windows `node --test frontend-tests/browser_child_login.test.cjs` trên `msedge.exe` thực tế: **2 passed, 0 failed, 0 skipped** (3.74 s)
- **Các Hạng mục Nghiệm thu AMD64 Gốc Còn Mở (`F-P0-05` vẫn OPEN cho đến khi chạy trên Windows 10/11 AMD64 gốc):**
  - Tái xác minh trên AMD64 gốc đối với **M2** (khóa khi hết hạn mức 180 s + cấp `+15m` nạp lại cảnh báo + biên lịch trình), **M4** (khởi động lại ngoại tuyến đầy đủ trên VirtualBox có đổi chỉ số card mạng), **M5** (xóa trực tuyến không cần khởi động lại thủ công + hạn mức đồng thời 2 thiết bị & đối soát ngoại tuyến đồng thời), và **Block 1 Node** (cả Edge và Chrome đều vượt qua độc lập trên Windows 10).
  - Các kiểm tra thủ công còn lại của **M1**: biến thể cache/BFCache trên Chrome/Edge, duy trì sau khi khởi động lại trình duyệt, ma trận dự phòng & miễn trừ NT6.
  - **M3**: Hoàn thành phép đo vật lý 1 giờ (45 phút hoạt động + 10 phút nhàn rỗi + 5 phút khóa máy).
  - **Đóng gói Giai đoạn 6 trên AMD64 Gốc**: Biên dịch `OGK-Agent-Setup-x64.exe` & `OGK-Server-Setup-x64.exe` qua Inno Setup 6 (`ISCC.exe`) trên AMD64 gốc và chụp ảnh màn hình cài đặt/UAC/Apps & Features/nâng cấp/gỡ cài đặt gốc.

### Mốc kiểm tra Giai đoạn 6 (Gia cố Sau Rà soát, Đồng bộ Nhánh, Xác minh Inno Setup 6 & Bàn giao AMD64 cho Nhóm)
- **Các Vấn đề Rà soát Giai đoạn 5 Đã Giải quyết (`f1d7b29`):**
  1. **`ClockTamper` Đo bằng Đồng hồ Đơn điệu (`packaging/run-windows-block2.ps1`):** Thay trần cố định 60 s bằng `[System.Diagnostics.Stopwatch]::StartNew()` (miễn nhiễm với bước nhảy đồng hồ hệ thống `Set-Date`), giới hạn mức sử dụng hoạt động nghiêm ngặt trong `0 <= delta <= ceil(measured_monotonic_sec) + 5s`.
  2. **Khôi phục Card mạng Đa-NIC Đóng An toàn (`agent/dns_settings.py`):** Dự phòng cũ Tầng 3 nay **chỉ** ánh xạ lại khi số lượng ứng viên khớp tuyệt đối (`len(candidates) == unresolved_without_meta`). Các cấu hình cũ đa-NIC mơ hồ (ví dụ: Ethernet + Wi-Fi không có GUID/Name đã lưu) sẽ đóng an toàn với `RuntimeError` thay vì chỉnh sửa nhầm NIC không liên quan; `restore()` cũng từ chối các card không khớp/mơ hồ và giữ lại nhật ký khôi phục.
  3. **Xác minh Trình duyệt Edge & Chrome Độc lập (`frontend-tests/browser_child_login.test.cjs`):** Đăng ký các ca kiểm thử đặt tên riêng biệt (`real browser [Edge]` và `real browser [Chrome]`) bất cứ khi nào cả hai đều được cài đặt; Chrome không bao giờ có thể che lấp lỗi của Edge.
  4. **Khôi phục `wipe-ack` Khi Cạn Thử lại / Bị Ngắt (`backend/tests/test_phase5_windows_fixes.py`):** Thêm kiểm thử hồi quy xác minh trường hợp cạn 3 lần thử lại (`ConnectError`), bị hủy giữa chừng (`CancelledError`), duy trì tombstone `wipe_token` trong SQLite, từ chối hồi sinh trạng thái trẻ và phát lại sạch sẽ khi kết nối lại.
- **Đồng bộ Nhánh (`d371dc7`):** Hợp nhất không phá hủy `origin/main` (`559f936`, báo cáo Wave 4 Stage 2 của thành viên nhóm trong `docs/windows-acceptance.md`) vào `feature/setup-onboarding` không có xung đột, bảo toàn toàn bộ các commit trước đó; `main` vẫn giữ nguyên tại `17b5cd2`.
- **Biên dịch Trình cài đặt Đồ họa Inno Setup 6.7.3 & Xác minh Đầu-Cuối (`ogk-utm`, VM Windows 11 ARM64 qua giả lập Prism x64 — CHỈ là xác minh khói, `verified_amd64: false`):**
  - Sửa lỗi chuyển tiếp `--service-name` trong `agent/maintenance_gui.py` (`perform_clean_uninstall`) và `packaging/install-windows.ps1` (phát hiện trong quá trình xác minh gỡ cài đặt cô lập).
  - Hoàn thiện giao diện tiếng Việt Inno Setup (`DisableWelcomePage=no`, `ClickNext`, `ClickFinish`, `WizardReady`, `ReadyLabel2b`, `UninstallAppFullTitle`, thoát ký tự `&&`, loại bỏ hộp thoại tiếng Anh thừa `"Select Setup Install Mode"` khỏi `installer-server.iss`).
  - **Các Tạo phẩm Kiểm thử Khói VM ARM64 Đã Build (`dist\`, đã dọn sau xác minh):**

| Tạo phẩm | PE Mục tiêu / Máy Build | Kích thước | SHA-256 | Trạng thái Xác minh |
| --- | --- | --- | --- | --- |
| `OGK-Agent-Setup-arm64.exe` | Inno Setup 6.7.3 trên VM ARM64 | 25,285,573 B (24.11 MB) | `04f33aa183bfcf60a56782a4299d35b5e80daa843dd19696b1e8b74f31e210cd` | Biên dịch sạch (`verified_amd64: false`); đã chụp GUI Welcome & Ready trong Session 1 |
| `OGK-Agent-Windows.zip` | x64 PE trên VM ARM64 (Prism) | 29,280,624 B (27.92 MB) | `0d0ee125d914f11d78d3df67761a49be9c2181876f6107545d37a3318e7e50c5` | Đã xác minh ZIP dự phòng + `CaiDat_MayCon.bat` đã sửa + `install-windows.ps1` |
| `OGK-Server-Setup-arm64.exe` | Inno Setup 6.7.3 trên VM ARM64 | 83,501,113 B (79.63 MB) | `a77d555e55911b510dc793fac37bd780d0fed961f8a7df85132306e7987b916a` | Cài đặt sạch đầu-cuối, Start Menu (3 lối tắt), Apps & Features, phục vụ HTTPS không Python/Git/Node với `PATH` tối giản (`/parent/`, `/kids/`, `/kids/agent-setup.exe`, `/kids/agent-windows.zip`, `/kids/extension.zip`, `/kids/SHA256SUMS.txt` đều HTTP 200), nâng cấp/sửa chữa và gỡ cài đặt sạch PASS (`verified_amd64: false`) |
| `OGK-Server-Windows-arm64.zip` | x64 PE trên VM ARM64 (Prism) | 88,059,167 B (83.98 MB) | `1ef4ae0d5ee243b54605eb377a8186f9ff3a70531a988c0b08684fa1cad9ae84` | ZIP di động dự phòng (`verified_amd64: false`) |

- **Danh mục Ảnh Chụp Màn hình Có thể Truy cập trong Dự án (`docs/evidence/onboarding-screenshots/`, 23 tệp PNG, tổng 1.1 MB):**
  - **Thiết lập Web Phụ huynh (3):** `web_p1_pairing_desktop.png`, `web_p1_policy_confirm.png`, `web_p1_pin_and_checklist.png`
  - **Trình cài đặt & Gỡ cài đặt Đồ họa Máy chủ (4):** `win_p6_server_installer_welcome.png`, `win_p6_server_installer_ready.png`, `win_p6_server_installer_finish.png`, `win_p6_server_uninstall_confirm.png`
  - **Trình hướng dẫn Thiết lập Máy chủ & Khay hệ thống (7):** `win_server_step1_preflight.png`, `win_p4_server_wizard_frozen.png`, `win_server_step2_account.png`, `win_server_step3_lan_fw.png`, `win_server_step4_cert.png`, `win_server_step5_ready.png`, `win_server_tray.png`
  - **Trình cài đặt Đồ họa Agent (2):** `win_p6_agent_installer_welcome.png`, `win_p6_agent_installer_ready.png`
  - **Trình hướng dẫn Máy con 4 bước, Trợ lý Tiện ích & Bảo trì (7):** `win_child_step1_server.png`, `win_child_step2_trust.png`, `win_child_step3_pair.png`, `win_child_step4_health.png`, `win_p4_extension_guide.png`, `win_child_maintenance.png`, `win_p4_maintenance_updated.png`

### Mốc kiểm tra Giai đoạn 7 (Điều tra Trực tiếp VM Máy chủ, Sửa Lỗi Treo HTTPS, Khởi tạo Sạch, Tin cậy TLS Trình duyệt & Khám phá LAN Liên-VM)
- **Điều tra Chỉ đọc Trực tiếp trên VM Máy chủ Bị lỗi `95deba1` (`WIN-OGK-SERVER`):**
  - Thu thập dữ liệu chỉ đọc từ `GetThreadWaitChain`, `PeekNamedPipe` (0 byte được rút), `netstat`, kho chứng chỉ, tường lửa và siêu dữ liệu SQLite trong lúc `PID 5544` / `PID 9520` bị bế tắc:
    - Luồng chính `PID 9520` (`TID 4292`, vòng lặp sự kiện asyncio) bị chặn trong nhân `WaitReason = Executive` (`WctStatusBlocked`).
    - Handle `0x4E4` của tiến trình cha `PID 5544` giữ **4,253 byte** bị kẹt trong đường ống `stderr` ẩn danh 4 KB của Windows không được đọc rút: 253 byte biểu ngữ khởi động Uvicorn + 10 traceback liên tiếp `ConnectionResetError: [WinError 10054]` của `WindowsProactorEventLoop` `_ProactorBasePipeTransport._call_connection_lost()` bị kích hoạt khi Edge đặt lại các socket TLS chưa tin cậy/nhàn rỗi.
    - `ogk.db` chứa `Demo child` (`...0003`) và 2 thiết bị giữ chỗ chưa ghép đôi (`...0004`, `...0005`, `v1_device_tokens = 0`) do `setup_server.py` gọi `seed`.
    - Chứng chỉ đang hoạt động (`CN=localhost`, thiếu `KeyUsage`/`EKU`/`SKI`) không có trong `CurrentUser\Root`, và Bước 4 chạy `certutil` đồng bộ trên luồng UI Tk với thời gian chờ 15 s.
- **Các Bản Sửa lỗi Tận gốc Đã Triển khai trên `feature/setup-onboarding`:**
  1. **`a6d084b` — Loại bỏ Bế tắc HTTPS, Bỏ Dữ liệu Mẫu Demo & Gia cố Tin cậy TLS Trình duyệt:**
     - `backend/scripts/server_tray.py`: Loại bỏ hoàn toàn `stderr=subprocess.PIPE`; chuyển hướng `stdin=DEVNULL` và `stdout/stderr` của tiến trình máy chủ con sang tệp nhật ký xoay vòng trên đĩa `state_dir/logs/server-runtime.log` (xoay vòng 2 MB, trích đoạn cuối đã ẩn thông tin nhạy cảm trong chẩn đoán). Thêm thăm dò sức khỏe HTTPS mức ứng dụng 5 trạng thái thực tế (`starting`, `healthy`, `unresponsive`, `error`, `stopped`) với thăm dò Khay hệ thống định kỳ không chặn, đồng nhất URL Cục bộ + LAN và trạng thái/nút tin cậy HTTPS trình duyệt trực tiếp.
     - `backend/serve.py`: Ghi đè `TLSConfig.get_loop_factory()` để chọn `asyncio.SelectorEventLoop` trên `win32` (ngăn cơn bão callback `WinError 10054` của CPython `ProactorEventLoop`), đặt `use_colors=False` và `timeout_keep_alive=15`, và bảo vệ stdio `None` trong bản build đóng băng `console=False`.
     - `backend/app/security.py`: Lưu bộ nhớ đệm đơn điệu `core_provisioned()` theo `(database.DB_PATH, id(database.SessionLocal))` để `authorize_request` tránh I/O SQLite đồng bộ trên vòng lặp sự kiện asyncio cho các yêu cầu tệp tĩnh/bảng điều khiển.
     - `backend/scripts/database.py`, `backend/server_entry.py`, `backend/scripts/setup_server.py`, `backend/app/routers/core.py`, `parent-app/onboarding-guide.js`: Thêm lệnh sản xuất sạch `init-household` (`--init-db`) chỉ tạo tài khoản phụ huynh (**0 trẻ, 0 thiết bị**, không có `Demo child`) trong khi vẫn giữ `seed` cho kiểm thử lab và `--create-schema` cho nâng cấp; thêm cờ `enrolled` vào phản hồi thiết bị và bảo vệ `onboarding-guide.js` khỏi đếm các thiết bị giữ chỗ chưa ghép đôi.
     - `backend/scripts/lab_tls.py`, `backend/scripts/server_preflight.py`, `backend/scripts/server_gui.py`: Bổ sung `CN=OpenGuard Kids Family Server` chuẩn RFC 5280, `KeyUsage` (`digitalSignature`, `keyCertSign`, `cRLSign`), `ExtendedKeyUsage (serverAuth)`, `SKI`, `AKI`; thêm xác minh thumbprint `check_server_cert_trusted_windows()`, cài đặt tin cậy bất đồng bộ 90 s kèm hướng dẫn khởi động lại Edge/Chrome, và cảnh báo hồ sơ mạng Windows `Public` (vẫn giữ tường lửa ít đặc quyền chỉ cho mạng `Private`).
  2. **`250f7b2` — Sửa Tuyến Thăm dò Sức khỏe:** Chuyển `probe_server_health()` từ `HEAD /kids/` (trả về HTTP 405) sang `HEAD /parent/` (HTTP 200 trên máy chủ đã cấp phát), phát hiện khi xác minh tệp EXE đã cài đặt trực tiếp trên `WIN-OGK-SERVER`.
  3. **`52e76bd` & `55e991d` — Sửa Khám phá LAN Windows Liên-VM:** Suy xuất địa chỉ quảng bá định hướng mạng con IPv4 (ví dụ `192.168.64.255`) khi `psutil.net_if_addrs()` trên Windows để `addr.broadcast=None`, thêm quy tắc tường lửa `UDP 8890` ít đặc quyền chỉ mạng `Private` song song với `TCP 8008`, và xử lý Windows Winsock `SIO_UDP_CONNRESET` / `WSAECONNRESET (10054)` trong `shared/lan_discovery_v1.py`. Đã xác minh trực tiếp khám phá không cần cấu hình từ VM Máy con (`192.168.64.2`) tìm thấy VM Máy chủ (`WIN-OGK-SERVER` tại `192.168.64.3:8008`, `trusted=False`).
- **Bằng chứng Xác minh (`55e991d`, xác minh khói VM ARM64 — cổng AMD64 gốc `F-P0-05` vẫn OPEN):**
  - **Bộ Kiểm thử Tự động (macOS `arm64`):** `design-system/generate.py --check` **13/13 PASS**; `node --test` **35/35 PASS**; `pytest` **499 passed, 1 skipped** (`test_agent_provisioning.py:878` không có `pwsh` trên macOS) + 1 lỗi lệch ngày múi giờ có từ trước trong `test_v1_dashboards.py:101` chưa chỉnh sửa khi chạy trong khoảng `00:00–12:00 +07:00` (ngày lịch New York chậm hơn Hồ Chí Minh).
  - **Xác minh Tệp EXE Đóng băng Đã Cài đặt trên `WIN-OGK-SERVER` (`192.168.64.3`, VM ARM64 giả lập Prism x64):**
    - Bảo toàn nâng cấp đè lên DB `95deba1`: **PASS** (toàn bộ 3 bản ghi trẻ hiện có + `secrets.json` được bảo toàn nguyên vẹn).
    - Gỡ cài đặt sạch + cài đặt sạch (`OGK-Server-Setup-arm64.exe`): **PASS** (`--init-db` tạo 1 phụ huynh, **0 trẻ, 0 thiết bị**; không có `Demo child`).
    - Microsoft Edge thực tế tin cậy HTTPS (không dùng `--ignore-certificate-errors`): **PASS** trên cả `https://localhost:8008/parent/` (đã xác minh đăng nhập phụ huynh + tiến độ thiết lập trống **0/5**) và `https://192.168.64.3:8008/parent/`.
    - Mạng LAN liên-VM (`192.168.64.2` → `192.168.64.3:8008`): TCP 8008 `True`, HTTPS `/kids/` HTTP `200` (`35ms`), khám phá UDP `8890` không cấu hình tìm thấy `WIN-OGK-SERVER (192.168.64.3:8008, prefix 2ac878f3, trusted=False)`.
    - **Kiểm thử Chịu tải HTTPS Liên tục 30 Phút trên EXE Đã Cài (`1,807.4 s`, 30 mẫu):** **15,967 yêu cầu HTTPS**, **0 lỗi**, **12 chu kỳ đăng nhập/đăng xuất đầy đủ**, **435 lần ngắt TLS đột ngột `SO_LINGER=0` (29 đợt × 15)**, **`max_close_wait = 0`**, **`win10054_count = 0`**, **`traceback_count = 0`** trên `1,004,626` B tệp `server-runtime.log`, RAM ổn định (`123.5 MB` → `114.1 MB`), handle ổn định (`309` → `291`), dừng/khởi động lại sạch sẽ (thăm dò `5.6 ms`).
  - **Các Tạo phẩm Kiểm thử Khói VM ARM64 `55e991d` Đã Build Lại & Dàn sẵn (`C:\OGK-UX-Review\` trên cả hai VM, `verified_amd64: false`):**
    - `OGK-Server-Setup-arm64.exe` (`83,518,380` B) — SHA-256: `d7e7696cb3e58798ef739d971153ccd2809ee178a543691069fdf6e9467a05ca`
    - `OGK-Server-Windows-arm64.zip` (`88,074,631` B) — SHA-256: `9d1233c2d175167a27396efa1971f4f5a2c97c44b3000695af48cfaea25ef1ac`
    - `OGK-Agent-Setup-arm64.exe` (`25,283,571` B) — SHA-256: `fcb4aaede72ef02d5db2b2f6c6e2c54c26f8ce4d7358d0e3ac7f87a3c1764e07`
    - `OGK-Agent-Windows.zip` (`29,282,448` B) — SHA-256: `131df9e9361f906ade2e9fe2a5ce39013cf7b249babde88ecf1b76c9a424ed9c`

### Mốc kiểm tra Giai đoạn 8A (Khắc phục Chức năng Sau Đánh giá Thiết lập Thủ công Hai-VM)
- **Commit (`d4eff00` trên `feature/setup-onboarding`):** Đã khắc phục các lỗi chức năng D1–D5 phát hiện trong quá trình kiểm thử đồ họa thủ công giữa `WIN-OGK-SERVER` (`192.168.64.3`) và `WIN-PVDT5LE5C5D` (`192.168.64.2`), trong khi giữ nguyên `main` (`17b5cd2`), `MMT-Report`, và `F-P0-05` (cổng phát hành AMD64 gốc).
- **Nguyên nhân Gốc Đã Xác nhận & Bản Sửa lỗi:**
  1. **D1 — Liên kết Đăng nhập của Con Dùng `localhost` (`PASS`):**
     - *Nguyên nhân gốc:* `parent-app/script.js` tạo liên kết nhanh trong hộp thoại PIN và URL `Copy Child Link` từ `${location.origin}/child/?device_id=...`, sinh ra `https://localhost:8008/...` bất cứ khi nào Bảng điều khiển Phụ huynh được mở cục bộ từ Trung tâm Điều khiển Máy chủ.
     - *Khắc phục:* Cung cấp `primary_origin` và `child_url` đã xác thực SAN từ `backend/app/services/binding.py:build_binding_info()` (bỏ qua header Host không tin cậy); thêm `extractValidatedRemoteOrigin()` và `buildRemoteChildPortalUrl()` vào `parent-app/device-status.js` và nối `parent-app/script.js` để phân giải origin LAN qua `/api/v1/server/binding-info` (lưu đệm theo phiên, xóa khi đăng xuất, có dự phòng an toàn).
  2. **D2 — Tiện ích Trình duyệt Mở Cổng `192.168.64.1` Thay vì Máy chủ (`PASS`):**
     - *Nguyên nhân gốc:* Điều tra chỉ đọc `Local Extension Settings` của Edge trên `WIN-PVDT5LE5C5D` chứng minh tiện ích chưa đóng gói vẫn giữ `v1Status.last_origin = "https://192.168.64.1:8008"` cũ từ đợt chạy lab trước. `worker.js:resolveTrustedV1Origin()` ghim vào origin cũ đó, còn `notices.html`/`notices.js` không có giao diện gọi `reset-trusted-origin`.
     - *Khắc phục:* Giữ nguyên cơ chế ghim origin `F-P0-04` (không truyền token sang origin không khớp); gắn nút `#reset-origin` rõ ràng (`Đổi địa chỉ máy chủ đã lưu`) trong `browser-extension/notices.html` & `notices.js` (ẩn khi đang kết nối hoặc khi `managed_origin` do chính sách doanh nghiệp áp đặt); cập nhật `worker.js:resetTrustedOrigin()` để xóa `everConnected` và gắn lại `connect.js` vào các tab `/child/` đang mở; gắn nhãn `#reconnect` kèm máy chủ đã ghim (`Mở Góc của con (<host>)`).
  3. **D3 — Tiện ích Trình duyệt Từ chối Kết nối Sau khi Con Đăng nhập (`PASS`):**
     - *Nguyên nhân gốc (Cơ chế Kép):* (a) Ghim origin cũ `192.168.64.1` khiến `worker.js:connect()` trả về `false` trần (`rejected`) mà không giải thích lệch origin; (b) khi bỏ qua bước tin cậy chứng chỉ HTTPS trình duyệt Windows (D4), `fetch()` của MV3 service worker ném lỗi TLS `TypeError` chưa xử lý (service worker không kế thừa thao tác nhấn "Proceed unsafe" ở cấp tab), cũng gom thành `rejected` trần.
     - *Khắc phục:* Cập nhật `browser-extension/worker.js:connect()`, `browser-extension/connect.js`, và `child-app/extension-connect.js` để trả về và hiển thị các lý do từ chối có cấu trúc riêng biệt (`origin_mismatch` kèm gợi ý origin đã ghim + hướng dẫn đặt lại, `network_or_tls_error` kèm hướng dẫn tin cậy chứng chỉ trình duyệt Windows, `auth_rejected` kèm hướng dẫn đăng nhập lại bằng PIN) trong khi vẫn từ chối nghiêm ngặt các origin trái phép/phiên không hợp lệ.
  4. **D4 — Xác minh Tin cậy HTTPS Trình duyệt Máy con (`PASS` — Phân loại là Bước Tùy chọn Bị Bỏ qua + Đã Bổ sung Khôi phục Điều kiện Tiên quyết):**
     - *Điều tra:* Chứng chỉ máy chủ (`CN=OpenGuard Kids Family Server`, SHA-1 `1C84E2ABD925B88D52C4EC9E5BA6590338F996C0`, SHA-256 `18:40:a5:fc:...`) hợp lệ chuẩn RFC 5280 với SAN `localhost, 127.0.0.1, 192.168.64.3`, `KeyUsage`, `EKU (serverAuth)`, `SKI`, `AKI`. Kiểm tra kho chứng chỉ trên `WIN-PVDT5LE5C5D` xác nhận chứng chỉ không có trong cả `CurrentUser\Root` lẫn `LocalMachine\Root` (nút tin cậy tùy chọn ở Bước 2 đã bị bỏ qua).
     - *Khắc phục:* Thêm hàm chỉ đọc `is_cert_trusted_in_windows_stores()` trong `agent/setup_wizard.py` và `inspect_browser_cert_trust()` + biểu ngữ trạng thái tin cậy trực tiếp & nút khôi phục rõ ràng cần quyền Administrator (hiển thị xác nhận SHA-256 đầy đủ, KHÔNG BAO GIỜ âm thầm) trong `agent/extension_guide.py`, đồng thời làm rõ ở Bước 2 rằng tin cậy chứng chỉ trình duyệt là bắt buộc để đồng bộ HTTPS của Tiện ích Trình duyệt.
  5. **D5 — Trạng thái Popup Lần Cài Đầu của Tiện ích Gây Hiểu nhầm (`PASS`):**
     - *Nguyên nhân gốc:* `worker.js:reconcileV1OnWorkerWake()` ghi đè vô điều kiện trạng thái ngắt kết nối bằng `reason = "browser_restarted"` mỗi khi `last_origin` tồn tại, và văn bản popup không tách biệt bảo vệ của tiện ích trình duyệt với bảo vệ Agent cốt lõi độc lập.
     - *Khắc phục:* Bảo toàn `not_connected` và `revoked_or_expired_token` qua các lần thức dậy của worker trong `worker.js` (theo dõi `everConnected`), và cập nhật `notices.js` để báo cáo các trạng thái tiếng Việt phân biệt, trung thực (`not_connected`, `browser_restarted`, `revoked_or_expired_token`/`auth_rejected`, `awaiting_policy`, `offline_cached`, `expired`, `connected`) đồng thời nêu rõ lớp bảo vệ DNS/thời gian cốt lõi của Agent chạy độc lập.
  6. **Phần 5 — Kiểm tra Hồi quy Tải xuống `/kids/` (`PASS`):**
     - Đã xác minh toàn bộ 5 điểm cuối (`/kids/agent-setup.exe`, `/kids/agent-windows.zip`, `/kids/public-trust.zip`, `/kids/SHA256SUMS.txt`, `/kids/extension.zip`) trả về HTTP `200` qua HTTPS mạng LAN với mã SHA-256 khớp từng byte và không có bí mật nào trong `public-trust.zip`. Không có điểm cuối truyền tải tải xuống nào bị sửa đổi.
- **Kết quả Xác minh (`d4eff00`, xác minh khói VM ARM64 — cổng AMD64 gốc `F-P0-05` vẫn OPEN):**
  - **Bộ Kiểm thử Tự động (macOS `arm64`):** `design-system/generate.py --check` **13/13 PASS**; `node --test` **37/37 PASS**; `pytest` **501 passed, 1 skipped** (`test_agent_provisioning.py:878` không có `pwsh` trên macOS) + 1 lỗi lệch ngày múi giờ có từ trước trong `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` chưa chỉnh sửa trong khoảng `00:00–12:00 +07:00`.
  - **Xác minh Tệp Nhị phân Thực & Edge Thực (`WIN-OGK-SERVER` cổng cô lập `8458` + `WIN-PVDT5LE5C5D`, không dùng cờ bỏ qua chứng chỉ, dữ liệu gia đình trực tiếp không bị đụng chạm):**
    - `OGK-Server.exe --init-db` + `--serve` bản `d4eff00` cô lập + toàn bộ 5 tệp tải `/kids/` khớp SHA-256 bản `d4eff00`: **PASS**.
    - Microsoft Edge thực tế (tin cậy thật trong `CurrentUser\Root`, không dùng `--ignore-certificate-errors`): popup lần đầu báo trung thực `not_connected` (**PASS**), Bảng điều khiển Phụ huynh tại `https://localhost:8458/parent/` sinh ra `https://192.168.64.3:8458/child/?device_id=...` (**PASS**), `origin_mismatch` với `192.168.64.1` cũ + đặt lại qua nút `#reset-origin` trong popup (**PASS**), đăng nhập PIN của con + kết nối tiện ích + đồng bộ chính sách v1 (**PASS**), chuyển hướng `declarativeNetRequest` trực tiếp từ `https://example.com/` → `blocked.html?kind=blocked&host=example.com&v=1` (**PASS**).
    - Kết nối lại sau khi khởi động lại trình duyệt: **PASS** trong bộ hồi quy tự động worker/popup của tiện ích (`browser-extension/tests/v1.test.cjs`); **PARTIAL** trong Edge headless (`--headless=new --load-extension` không nạp lại tiện ích giải nén phía CLI ở lần khởi chạy headless thứ hai — cần xác minh trực quan khi đánh giá Edge tương tác thủ công).
    - `WIN-PVDT5LE5C5D` tệp đóng băng `d4eff00` `OGK-Agent.exe self-check --no-tk` + `_internal\extension` đóng gói kèm + hàm chỉ đọc `inspect_browser_cert_trust()` trả về chính xác `untrusted` kèm đúng SHA-256: **PASS**.
- **Tạo phẩm VM ARM64 Giai đoạn 8A Cuối (`d4eff00`) Đã Dàn sẵn (`C:\OGK-UX-Review\` trên CẢ `WIN-OGK-SERVER` và `WIN-PVDT5LE5C5D`, `verified_amd64: false`):**

| Tạo phẩm | Kích thước | SHA-256 |
| --- | --- | --- |
| `OGK-Server-Setup-arm64.exe` | 83,532,009 B | `370053a3c67840bee7bf43232be3c75ad63de6bead719b83c598287fa795ffed` |
| `OGK-Server-Windows-arm64.zip` | 88,091,829 B | `f965ffee2e4f76cf509545b8dd648fea5718b96d921abf103c1dc04f95610699` |
| `OGK-Agent-Setup-arm64.exe` | 25,292,880 B | `add5850753c6e39b769c5b98ef636a57fd37cef72ffe3efe7c4a7ab46fd6cb3d` |
| `OGK-Agent-Windows.zip` | 29,287,410 B | `8632ec4ce18fa93788a987ab9d62f25c02e6c467cbff25b1beea6c56c88b0ab5` |
| `OGK-Browser-Extension.zip` | 33,121 B | `1fc6ac9d2022f640b463d198fdf7c1c58e7b23f8a038587e1894278d88dbb008` |

### Danh sách Tồn đọng UX/UI Giai đoạn 8B & Mốc Triển khai Giai đoạn 8B.1
Toàn bộ 13 hạng mục hoàn thiện UX/UI từ đợt đánh giá thủ công hai-VM đã được triển khai ở cấp mã nguồn trong **Giai đoạn 8B.1** trên `feature/setup-onboarding` (giữ nguyên các commit Giai đoạn 8A `d4eff00`/`9881603`, `main` `17b5cd2` và `MMT-Report`; không thực hiện thay đổi SSH/VM nào trong khi tài khoản VM Máy chủ bị khóa):

- **Các Commit Giai đoạn 8B.1:**
  1. `386d9bf` — **Trình cài đặt Windows Có Thương hiệu & Việt hóa (`design-system/generate.py`, `packaging/assets/*.bmp`, `packaging/installer-server.iss`, `packaging/installer-agent.iss`):**
     - Bổ sung tạo ảnh BMP 24-bit tất định không phụ thuộc thư viện ngoài vào `design-system/generate.py` (17 tài nguyên sinh tự động được kiểm tra bởi `--check`), tạo bộ hình ảnh thương hiệu OpenGuard Kids riêng biệt (thanh bên `164×314` + tiêu đề `55×58`) cho trình cài đặt Máy chủ và Agent.
     - Thay `StatusExtractingFiles` không hợp lệ bằng các khóa `[Messages]` tiếng Việt hợp lệ của Inno Setup 6 (`StatusExtractFiles`, `StatusCreateDirs`, `StatusCreateIcons`, `StatusCreateRegistryEntries`, `StatusRunProgram`, `StatusRollback`, `ApplicationsFound`, v.v.), bỏ văn bản trùng lặp, bổ sung `[Code]` `InitializeWizard()` phân biệt thông điệp cài mới so với nâng cấp bảo toàn dữ liệu, và làm rõ bảo vệ chỉ bắt đầu sau khi ghép đôi và xác nhận chính sách ban đầu.
  2. `01d19b9` — **Giao diện Desktop & Trình bày Tin cậy Chứng chỉ (`backend/scripts/server_preflight.py`, `backend/scripts/server_tray.py`, `backend/scripts/server_gui.py`, `agent/setup_wizard.py`, `agent/extension_guide.py`):**
     - Thêm `read_cert_fingerprints()` & `read_ca_windows_sha1()` cùng `CREATE_NO_WINDOW` cho các lệnh thăm dò chỉ đọc `certutil`/`netsh` trên Windows (loại bỏ cửa sổ console chớp nháy mà không ẩn hộp thoại bảo mật OS).
     - Nâng cấp Trung tâm Điều khiển Máy chủ (`server_tray.py`) với thân cửa sổ cuộn an toàn DPI, `wraplength` động, tách riêng các hàng URL Cục bộ Phụ huynh so với LAN (`/parent/`, `/kids/`) kèm nút Sao chép 1 cú nhấp, chi tiết kỹ thuật SHA-256 & SHA-1 Windows có thể thu gọn, và giải thích rõ vì sao Windows Security Warning hiển thị SHA-1 trong khi OGK hiển thị SHA-256.
     - Hoàn thiện Bước 4 Máy chủ và Bước 2 Agent về xác thực chứng chỉ (giải thích tiếng Việt dễ hiểu, Sao chép SHA-256, chi tiết SPKI/khóa ký thu gọn, hiển thị SHA-1 Windows tương ứng trước khi xác nhận trên OS).
     - Tách Bước 4 **Bảo vệ Agent Cốt lõi 5 hạng mục** khỏi **Bước tiếp theo cho Tiện ích Trình duyệt** (nút CTA nổi bật tới `agent/extension_guide.py`); nâng cấp `extension_guide.py` với thẻ hướng dẫn tương tác **Microsoft Edge** / **Google Chrome**, chỉ dẫn thư mục `manifest.json`, khôi phục origin cũ và dấu hiệu xác nhận hoàn tất.
  3. `20ec1f0` & `07e6f21` — **Thiết lập Web & Popup Tiện ích Mở rộng (`backend/app/kids_app.py`, `backend/app/assets/v1.css`, `parent-app/binding-wizard.js`, `parent-app/onboarding-guide.js`, `parent-app/index.html`, `parent-app/script.js`, `child-app/index.html`, `child-app/v1.html`, `child-app/v1.js`, `child-app/extension-connect.js`, `child-app/child.css`, `browser-extension/notices.*`):**
     - Đơn giản hóa `/kids/` để đưa trình cài đặt Windows khuyến nghị + `public-trust.zip` + 3 bước theo thứ tự + mục `#extension` riêng (Chrome/Edge + `manifest.json`) lên đầu, cất ZIP dự phòng, `SHA256SUMS.txt`, PowerShell `Get-FileHash`, SPKI và URL API vào trong `<details>`. Không thay đổi điểm cuối truyền tải tải xuống nào.
     - Thu gọn hướng dẫn ghép đôi Bước 1 & Bước 2 đã hoàn tất vào `<details id="binding-completed-steps">` ngay khi `boundDevice && policyPublished`, hiển thị trạng thái hoàn tất tập trung kèm CTA tạo PIN và liên kết hướng dẫn Tiện ích.
     - Hoàn thiện Hộp thoại Mã PIN con Trực tiếp để phân biệt tạo mới với cập nhật, ẩn `<select>` thừa khi trẻ chỉ có 1 thiết bị, và chuyển sang **Màn hình Thành công** riêng sau khi lưu (ẩn biểu mẫu chỉnh sửa) hiển thị URL LAN của Con ở Giai đoạn 8A + Sao chép + **"Xong"** + **"Đổi lại mã PIN"**.
     - Hoàn thiện trang Đăng nhập của Con để ẩn UUID đã nhận diện sẵn sau thẻ gọn `✓ Đã nhận diện sẵn máy tính này` (kèm dự phòng `Đổi mã thiết bị` và chỉ dùng `sessionStorage` — bảo toàn không dùng `localStorage`), tự động đặt con trỏ vào `Mã PIN`, và thêm ghi chú *"Quên mã PIN?"*.
     - Thêm thẻ thiết lập/kết nối lại Tiện ích Trình duyệt theo ngữ cảnh + ngăn hướng dẫn Chrome/Edge trực tiếp trên Trang chủ của Con sử dụng `probeExtensionBridge()` im lặng (không bao giờ báo sai giữa chưa cài và bị tắt), và hoàn thiện `notices.html`/`notices.js` với `#agent-note` riêng tách trạng thái tiện ích trình duyệt khỏi lớp bảo vệ Agent cốt lõi độc lập.
- **Xác minh Cục bộ Giai đoạn 8B.1 (macOS `arm64` — KHÔNG phải xác minh đồ họa Windows gốc):**
  - `design-system/generate.py --check`: **17/17 PASS** (đã xác minh cục bộ).
  - `node --test`: **38/38 PASS** (đã xác minh cục bộ).
  - `pytest` (toàn bộ bộ kiểm thử ngoài sandbox): **504 passed, 1 skipped** (`test_agent_provisioning.py:878` không có `pwsh` trên macOS), **1 lỗi lệch ngày múi giờ có từ trước** trong `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` chưa chỉnh sửa (đã xác minh cục bộ).
  - Kiểm tra bố cục đáp ứng & chuyển trạng thái UI trên Chrome headless macOS cục bộ (`/kids/`, màn hình thành công hộp thoại PIN `/parent/`, đăng nhập nhận diện sẵn `/child/` + ngăn tiện ích Trang chủ ở các kích thước `1280×800`, `768×800`, `390×844`): **PASS** (không tràn ngang; đã xác minh cục bộ trên macOS — xác minh DPI/Inno/Tkinter/Edge trên Windows được chuyển sang Giai đoạn 8B.2).

### Trạng thái Build & Nghiệm thu Đồ họa Hai-VM Giai đoạn 8B.2 (Gộp 8A + 8B.1)
- **Commit Build Gộp Cuối cùng (`2dc6706` trên `feature/setup-onboarding`):** Bao gồm `7b54163` (làm rõ mã thiết bị điền sẵn & tách tính độc lập kiến trúc của Agent khỏi sức khỏe runtime đã xác minh) và `2dc6706` (sửa `TWizardForm.ReadyLabel` trên Inno Setup 6.7.3).
- **Xác minh Build & Đóng gói (`WIN-PVDT5LE5C5D`, VM ARM64 — `verified_amd64: false`):**
  - Biên dịch sạch `OGK-Agent-Setup-arm64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-arm64.exe`, `OGK-Server-Windows-arm64.zip`, và `OGK-Browser-Extension.zip` qua PyInstaller 6.16.0 + Inno Setup 6.7.3 với **không có cảnh báo Inno Setup nào** (`ISCC` nạp sạch cả 4 ảnh BMP thương hiệu và mọi khóa `[Messages]` tiếng Việt) và **không có tệp fixture/xem trước nào** (`DIST_AUDIT=CLEAN`).
  - **Các Tạo phẩm `2dc6706` Đã Dàn sẵn Cuối cùng (`C:\OGK-UX-Review\` trên CẢ `WIN-OGK-SERVER` và `WIN-PVDT5LE5C5D`):**

| Tạo phẩm | Kích thước (byte) | SHA-256 |
|---|---|---|
| `OGK-Server-Setup-arm64.exe` | 83,524,288 | `78db4f7a2b955d52c07d9223b364aa16375c6f7c0b37b39dc7fd746e91877b62` |
| `OGK-Server-Windows-arm64.zip` | 88,098,045 | `b70a9b6d95665393deb380b221b6599435a9ccd5a2914588f797abb3ce8271d7` |
| `OGK-Agent-Setup-arm64.exe` | 25,283,344 | `2b30233d2a4f13a80d4408782ef9565ce1f8366feec79ebfbc734c1f12a6a159` |
| `OGK-Agent-Windows.zip` | 29,290,013 | `07cf916b6fe4dfed2cf7d70fe4ff66aa96fdd4a197b10a7c04242953fa315290` |
| `OGK-Browser-Extension.zip` | 33,176 | `f418313cdff57eb759ca829237fa454205990d3d01978c8336189916a203a2f0` |

- **Xác minh Tự động Không Phá hủy trên Tệp Đóng băng tại `WIN-OGK-SERVER` (`2dc6706`, cổng cô lập `8458`, dữ liệu gia đình trực tiếp không bị đụng chạm):**
  - Xác minh SHA-256 đã dàn sẵn trên cả hai VM: **PASS**.
  - `OGK-Server.exe --init-db` + `--serve` bản `2dc6706` cô lập + siêu dữ liệu `/kids/` thực tế `24.1 MB` `arm64` + toàn bộ 5 tệp tải `/kids/` khớp SHA-256 bản `2dc6706`: **PASS**.
  - Bảng điều khiển Phụ huynh HTTPS thực (`https://localhost:8458/parent/`) → thẻ chỉ đọc một thiết bị trên hộp thoại PIN & trạng thái thành công riêng phát ra đúng URL LAN SAN `https://192.168.64.3:8458/child/?device_id=...`: **PASS**.
  - Microsoft Edge headless (tin cậy `CurrentUser\Root` Windows, không bỏ qua chứng chỉ): popup lần đầu báo trung thực `not_connected` + `#agent-note` (**PASS**), đăng nhập của Con điền sẵn (`Đã điền sẵn mã thiết bị (cần nhập mã PIN)`, ẩn UUID) (**PASS**), thẻ tiện ích trung thực trên Trang chủ của Con + từ chối origin `.1` cũ + đặt lại qua popup + kết nối + đồng bộ v1 (**PASS**), `https://example.com/` → `blocked.html?kind=blocked&host=example.com&v=1` (**PASS**).
  - Kiểm tra ổn định ngắt TLS có mục tiêu Giai đoạn 7 trên `OGK-Server.exe` bản `2dc6706`: **50 yêu cầu HTTPS + 30 lần ngắt TLS đột ngột `SO_LINGER=0`, 0 lỗi, 0 `CLOSE_WAIT`, 0 `WinError 10054`, 0 traceback** (**PASS**).
- **Nghiệm thu Đồ họa Desktop Tương tác & Khắc phục Sau Kiểm thử Thủ công (Theo dõi trong [docs/handoff.md](./handoff.md)):**
  - Đã hoàn thành nghiệm thu thủ công hai-VM Windows ARM64 trên `2dc6706` và ghi nhận các phát hiện P0/P1/P2 trong [docs/handoff.md](./handoff.md) (`MT-09`, `MT-01`–`MT-08`, `UX-01`–`UX-12`).
  - **Giai đoạn 1 Sau Kiểm thử Thủ công (`MT-09`, commit `4c90f36`):** Đã sửa rò rỉ socket Uvicorn IPC của `OGKAgentService` (`WinError 10048` / `SystemExit: 3`) khi chuyển đổi tài khoản Windows (`agent/service_runtime.py`, `agent/service_platform.py`, `agent/service_cli.py`). **VERIFIED PASS trên Windows ARM64 (`WIN-PVDT5LE5C5D`)** trên toàn bộ 14 tiêu chí nghiệm thu Admin + Standard User (`OGKChild`) (`0` lỗi Event Log, `5` lần chuyển `session_changed` sạch sẽ, xác nhận duy trì sau khởi động lại).
  - **Cổng phát hành Windows `AMD64` gốc (`F-P0-05`) vẫn OPEN.**

### Danh sách Kiểm tra Nghiệm thu Thủ công Hai-VM Hoãn lại Giai đoạn 8B.2
Thực hiện sau khi khôi phục quyền truy cập tài khoản VM Máy chủ (`WIN-OGK-SERVER`) và biên dịch lại bộ cài đặt + tạo phẩm tiện ích mở rộng Giai đoạn 8B.1 mới từ commit cuối cùng của `feature/setup-onboarding`:

| # | Hạng mục Nghiệm thu | Phạm vi | Kết quả Kỳ vọng |
|---|---|---|---|
| 1 | **Thương hiệu & Việt hóa Trình cài đặt Mới** | `.exe` Máy chủ + Agent | Hiển thị hình ảnh BMP khiên/máy chủ & khiên/màn hình OGK; không còn chuỗi tiến trình tiếng Anh (`StatusExtractFiles` v.v. bằng tiếng Việt); nội dung cài mới không bao giờ ngụ ý bảo vệ đã bật trước khi hoàn tất thiết lập. |
| 2 | **Nâng cấp Tại chỗ & Bảo toàn Dữ liệu** | `.exe` Máy chủ + Agent | Chạy lại trình cài đặt đè lên bản cài sẵn hiển thị nội dung *"Nâng cấp"* và bảo toàn nguyên vẹn tài khoản phụ huynh, hồ sơ trẻ, thiết bị đã ghép đôi, chính sách và chứng chỉ TLS. |
| 3 | **Trình hướng dẫn Thiết lập Windows & Tỷ lệ DPI** | Trình hướng dẫn Máy chủ + Khay + Trình hướng dẫn Agent | Kiểm tra tỷ lệ DPI 100% và 125%/150%: không cắt chữ, Trung tâm Điều khiển Máy chủ cuộn được, tách biệt nút Sao chép Cục bộ so với LAN, không chớp cửa sổ cmd khi thăm dò chứng chỉ chỉ đọc. |
| 4 | **Xác thực Chứng chỉ & Khôi phục Tin cậy Trình duyệt** | VM Phụ huynh + VM Con | Xác nhận SHA-256 + thumbprint SHA-1 Windows khớp hộp thoại OS Security Warning; xác minh khôi phục tin cậy do người dùng cho phép trong `OGK-Agent.exe extension-guide` (Run as Admin) loại bỏ cảnh báo `"Not secure"` của Edge sau khi khởi động lại Edge. |
| 5 | **Liên kết LAN Phụ huynh-sang-Con (Giai đoạn 8A D1 + Thành công PIN 8B.1)** | Web Phụ huynh trên `localhost` | Tạo/cập nhật Mã PIN con chuyển hộp thoại sang màn hình thành công riêng (ẩn biểu mẫu) hiển thị `https://<server-lan-ip>:8008/child/?device_id=...` kèm nút Sao chép hoạt động + *"Đổi lại mã PIN"*. |
| 6 | **Tải xuống `/kids/` Thực tế & Xác minh SHA-256** | VM Con qua LAN | Trình cài đặt EXE chính, `public-trust.zip`, ZIP `#extension`, và ZIP dự phòng thu gọn + `SHA256SUMS.txt` tải về đúng kích thước & SHA-256. |
| 7 | **Hoàn tất Ghép đôi & Đồng bộ Chính sách** | VM Phụ huynh + Con | Sau khi ghép đôi & xác nhận chính sách v1 ban đầu, hướng dẫn ghép đôi Bước 1/2 đã hoàn tất tự thu gọn sạch sẽ; Bước 4 Agent tách rõ sức khỏe cốt lõi 5/5 khỏi bước tiếp theo cho Tiện ích Trình duyệt. |
| 8 | **Đăng nhập của Con & Thiết lập Tiện ích Có Hướng dẫn** | Edge VM Con | Mở liên kết LAN `?device_id=...` ẩn UUID thô sau thẻ sẵn sàng, tự đặt con trỏ vào ô PIN; sau khi đăng nhập, Trang chủ của Con hiển thị thẻ thiết lập/kết nối lại tiện ích trung thực kèm các bước `manifest.json` cho Edge/Chrome. |
| 9 | **Khởi tạo Origin Tin cậy, Đặt lại Origin Cũ & Đồng bộ Edge Thực** | Edge VM Con | Popup lần đầu báo trung thực `not_connected` (không bao giờ là `browser_restarted`) + ghi chú Agent độc lập; origin `.1` cũ kích hoạt `origin_mismatch` có hướng dẫn + khôi phục bằng nút *"Đổi địa chỉ máy chủ đã lưu"* trên popup; kết nối đồng bộ chính sách v1 (`Đang bảo vệ`). |
| 10 | **Kiểm thử Khói Lọc Trang web & Khởi động lại Edge Tương tác** | Edge VM Con | Tên miền thử nghiệm bị chặn chuyển hướng tới `blocked.html`; đóng & mở lại Edge tương tác hiển thị đúng trạng thái khởi động lại, `#reconnect` trỏ tới `https://<server-lan-ip>:8008/child/?device_id=...`, và kết nối lại bằng PIN khôi phục `Đang bảo vệ`. |
| 11 | **Cổng Phát hành Windows AMD64 Gốc (`F-P0-05`)** | PC/VM x64 gốc | Vẫn **OPEN** — xác minh trên UTM ARM64 chỉ là kiểm thử khói và KHÔNG thay thế cho nghiệm thu AMD64 gốc (Phần 8 bên dưới). |

---

## 8. Bàn giao Xác minh Phát hành Windows 10/11 AMD64 Gốc (Danh sách Kiểm tra cho Thành viên Nhóm)

> **Nhánh Mục tiêu:** `feature/setup-onboarding` (đồng bộ qua `git fetch --all && git checkout feature/setup-onboarding`; xác minh chính xác mã commit HEAD được ghi trong thông điệp bàn giao cuối Giai đoạn 6).
> **Chính sách Cổng Phát hành:** `F-P0-05` BẮT BUỘC phải giữ trạng thái **OPEN** cho đến khi mọi hàng bắt buộc bên dưới được ghi nhận kèm bản build OS thực tế, checksum SHA-256, nhật ký, số đo và ảnh chụp màn hình trên **Windows 10/11 AMD64 gốc** (kiểm thử khói trên VM ARM64 KHÔNG đóng được `F-P0-05`).

### 8.1 Môi trường & Điều kiện Tiên quyết
- Máy Windows 10/11 x64 gốc (`AMD64`, ví dụ VirtualBox/VMware có AMD-V/VT-x hoặc PC x64 vật lý) kèm các ảnh chụp snapshot VM sạch (`S0-clean`, `S1-built`, `S2-enrolled`).
- Công cụ máy build: CPython 3.13 (64-bit x64 có Tk), Git, Node.js (LTS hiện tại), **Inno Setup 6** (`ISCC.exe`), Google Chrome + Microsoft Edge.
- Máy mục tiêu kiểm thử ngoại tuyến sạch (hoặc snapshot chưa cài Python/Git/Node) để xác minh `OGK-Server-Setup-x64.exe` và `OGK-Agent-Setup-x64.exe` không phụ thuộc môi trường.
- Chỉ dùng hồ sơ trẻ thử nghiệm tổng hợp; tuyệt đối không dùng dữ liệu trẻ em thật.

### 8.2 Lệnh Build AMD64 Gốc Có thể Tái lập
```powershell
git fetch --all
git checkout feature/setup-onboarding
py -3.13 -m venv .venv

# 1. Build OGK-Agent + OGK-Agent-Setup-x64.exe + fallback ZIP
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-windows.ps1 -RequireInstaller

# 2. Build OGK-Server + OGK-Server-Setup-x64.exe (embedding Agent .exe & .zip)
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 -IncludeAgentPackage -RequireInstaller
```
**Kiểm tra Cổng Build:**
- Không có cảnh báo `[WARN-NON-X64]` trong nhật ký build.
- Cả `dist\OGK-Agent-build-info.json` và `dist\OGK-Server-x64-build-info.json` đều hiển thị `"host_arch": "AMD64"` và `"verified_amd64": true`.
- Ghi lại kích thước và SHA-256 của `OGK-Agent-Setup-x64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-x64.exe`, và `OGK-Server-Windows-x64.zip`.

### 8.3 Định nghĩa Tiêu chí Xác minh
- **PASS:** Mọi hành vi kỳ vọng đều quan sát được kèm bằng chứng nhật ký/checksum/ảnh chụp khớp trên AMD64 gốc.
- **FAIL:** Sập ứng dụng, ngoại lệ chưa xử lý, suy thoái bất biến bảo mật, khẳng định kiểm thử thất bại hoặc gián đoạn mạng/DNS không khôi phục được.
- **PARTIAL:** Luồng chính hoạt động nhưng một hoặc nhiều mục kiểm tra con vẫn mở hoặc chưa xác minh (không thể đóng `F-P0-05`).
- **NOT TESTED:** Chưa thực thi trên AMD64 gốc (được coi là còn mở).

### 8.4 Ma trận Kiểm thử AMD64 Gốc Bắt buộc

| ID | Phạm vi | Quy trình | Kết quả Kỳ vọng & Bằng chứng Bắt buộc |
| --- | --- | --- | --- |
| **I1** | **Trình cài đặt Đồ họa Máy chủ (PC Sạch, Không Python)** | Chạy `OGK-Server-Setup-x64.exe` trên VM Windows x64 sạch không có Python/Git/Node. Hoàn tất Trình hướng dẫn Máy chủ 5 bước → Khay hệ thống. | Cài vào `%LOCALAPPDATA%\Programs\OGK-Server`, đăng ký Apps & Features & Start Menu, khởi động HTTPS không cần Python, phục vụ `/kids/agent-setup.exe` & `/kids/extension.zip`. Chụp ảnh: tiến trình cài đặt, mục Apps & Features, Trình hướng dẫn Máy chủ & Khay. |
| **I2** | **Trình cài đặt Đồ họa Agent, Nâng cấp & Gỡ cài đặt** | Tải `OGK-Agent-Setup-x64.exe` từ `/kids/`, xác minh SHA-256, cài bằng quyền Admin, hoàn tất Trình hướng dẫn Máy con 4 bước + Trợ lý Tiện ích. Chạy lại trình cài đặt đè lên dịch vụ đang chạy (nâng cấp khi bị khóa). Gỡ cài đặt qua Apps & Features. | Hộp thoại UAC, ACL `C:\Program Files\OGK-Agent` (`Users:RX`), tự mở trình hướng dẫn 4 bước, nâng cấp bảo toàn `ProgramData`, gỡ cài đặt khôi phục DNS/DoH sạch sẽ. Chụp ảnh: hộp thoại UAC từ máy chủ host, thanh tiến trình, mục Apps & Features, hoàn tất gỡ cài đặt. |
| **I3** | **Dự phòng Batch (`CaiDat_MayCon.bat`)** | Giải nén `OGK-Agent-Windows.zip` và chạy `CaiDat_MayCon.bat` bằng quyền Admin. | Không có `'Quan' is not recognized` hay `. was unexpected at this time.`; cài đặt sạch sẽ và khởi chạy Trình hướng dẫn Thiết lập. Chụp đầu ra console. |
| **B1** | **Bộ Kiểm thử Block 1 & Kiểm thử Node Edge/Chrome Độc lập** | `powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All` | Tiền kiểm tra AMD64 gốc, 6/6 PowerShell AST, cô lập DPAPI, 50/50 chặn + 20/20 DNS giáo dục, SafeSearch, NT6, lưu giữ 90 ngày, toàn bộ `pytest` Windows, VÀ **cả hai** `real browser [Edge]` và `real browser [Chrome]` đều PASS độc lập (đính kèm `summary.md`). |
| **B2** | **Bộ Kiểm thử Block 2 (`ClockTamper` + ACL + App SHA-256 + Hiển thị + DNS)** | `powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All` | Cấp thêm giờ liên tục, từ chối ACL, chặn ứng dụng đổi tên theo SHA-256 & vô hiệu hóa v2, dừng hiển thị + khôi phục DNS, và `ClockTamper` (`0 <= delta <= ceil(measured_monotonic_sec) + 5s`, có ghi nhật ký `clock_rollback`). Đính kèm `summary.md`. |
| **M1** | **Tiện ích Trình duyệt Chrome & Edge** | Cài thư mục `extension/` đóng gói kèm trên Chrome & Edge qua `OGK-Agent.exe extension-guide`, kết nối qua `/child/?device_id=...` + Mã PIN con. | Kiểm thử chuyển hướng tên miền bị chặn, chặn tab lưu bộ nhớ đệm/BFCache, trung thực trạng thái sau khi khởi động lại toàn bộ trình duyệt, ma trận dự phòng DNS & miễn trừ NT6. |
| **M2** | **Hết Hạn mức, Khóa máy, Nạp lại Cảnh báo `+15m` & Biên Lịch trình** | Phát hành chính sách hạn mức 180 s/ngày; dùng hết 180 s thời gian hoạt động; cấp `+15m`; kiểm thử biên lịch trình. | Cảnh báo trước 1 phút + thông báo sắp khóa → Windows khóa sạch ở 180 s với **không có `AttributeError`**, `OGKAgentService` vẫn `Running`; `+15m` mở khóa & nạp lại cảnh báo; biên lịch trình khóa trong vòng 5 s. |
| **M3** | **Phép đo Vật lý 1 Giờ** | Chạy phiên liên tục 45 phút hoạt động + 10 phút nhàn rỗi + 5 phút khóa máy đối chiếu báo cáo máy chủ. | Thời lượng hoạt động báo cáo khớp 45 phút vật lý trong sai số lấy mẫu cho phép; khoảng nhàn rỗi (>5 phút) và khóa máy không bị tính giờ. |
| **M4** | **Khởi động lại Ngoại tuyến & Dịch chuyển Chỉ số Card mạng** | Ngắt kết nối NIC máy khách, khởi động lại Windows ngoại tuyến (xác minh dịch chuyển chỉ số `Get-NetAdapter` nếu tạo lại, hoặc kiểm thử trên đa-NIC + đơn-NIC), sau đó kết nối lại. | `OGKAgentService` khởi động sạch khi ngoại tuyến không có `JSONDecodeError`, ánh xạ lại theo `InterfaceGuid`, bảo toàn thực thi/khôi phục DNS và đồng bộ khi kết nối lại. |
| **M5** | **Sử dụng Hai Thiết bị, Đối soát Ngoại tuyến Đồng thời & Xóa Trực tuyến** | Ghi danh Máy khách A & Máy khách B cho cùng một trẻ; chạy sử dụng đồng thời & kết nối lại ngoại tuyến đồng thời; xóa trẻ khi A đang trực tuyến và B ngoại tuyến. | Hạn mức đồng thời hội tụ chính xác; **Máy khách A chuyển sang `applied` tự động KHÔNG CẦN khởi động lại dịch vụ thủ công**; Máy khách B chuyển sang `applied` khi kết nối lại; lần tải lên trễ trả về `401`. |
| **M6** | **Xác minh Gỡ cài đặt Sạch** | Gỡ cài đặt qua Apps & Features (hoặc GUI Bảo trì) trên cả hai máy khách. | SCM `1060`, các thư mục OGK không còn (nếu chọn xóa dữ liệu), khóa `DnsOverHttpsMode` của Chrome/Edge không còn, DNS ngoài & HTTPS 200 được khôi phục. |

### 8.5 Danh sách Chụp ảnh Thủ công (Ảnh Không thể Chụp Tự động ở Session 1)
Chụp các ảnh sau trên máy chủ host/desktop của VM AMD64 gốc và lưu trữ kèm `summary.md`:
1. Hộp thoại Windows UAC secure-desktop khi khởi chạy `OGK-Agent-Setup-x64.exe` (chụp từ cửa sổ VM trên máy host).
2. Thanh tiến trình giải nén/cài đặt trực tiếp của Inno Setup trong khi cài `OGK-Agent-Setup-x64.exe`.
3. Mục Windows *Settings → Apps → Installed apps* hiển thị **OpenGuard Kids Server (Máy chủ Gia đình)** và **OpenGuard Kids Agent (Bảo vệ máy con)**.
4. Hộp thoại hỏi giữ/xóa dữ liệu khi gỡ cài đặt Agent (`AskRemoveData`) và kiểm tra khôi phục DNS sau gỡ cài đặt (`ipconfig /all` + không còn registry DoH trình duyệt).

---

## 7. Danh sách Kiểm tra Xác minh Tương tác Windows Thủ công & Chụp ảnh Màn hình

Chạy từ **phiên desktop Windows tương tác (Session 1)** sử dụng trạng thái tạm thời cô lập (`C:\Temp\ogk-verify\`) — tuyệt đối không chạy trên dữ liệu thật:

| # | Màn hình / Trạng thái Mục tiêu | Lệnh (từ thư mục gốc kho mã có `.venv`) | Xác minh & Ảnh chụp Màn hình Kỳ vọng |
| --- | --- | --- | --- |
| 1 | **Trình hướng dẫn Máy con Bước 1 (Khám phá + Đa Máy chủ + URL Thủ công)** | `.venv\Scripts\python.exe -m agent.setup_wizard --data-dir C:\Temp\ogk-verify\agent --step 1` | Nhấn *"Tìm máy chủ trong mạng LAN"*; xác minh danh sách máy chủ ứng viên (hoặc thông báo dự phòng rõ ràng khi bật AP-isolation) + ô URL HTTPS chỉnh sửa được + bộ chọn `public-trust.zip`. |
| 2 | **Trình hướng dẫn Máy con Bước 2 (Xác thực Tin cậy Ngoại băng)** | Chọn `public-trust.zip` → Tiếp tục | Xác minh Mã An toàn nhóm ký tự song song với SHA-256 đầy đủ 64 ký tự + SPKI pin + ô đánh dấu xác nhận bắt buộc + nút tin cậy chứng chỉ Windows tùy chọn. |
| 3 | **Trình hướng dẫn Máy con Bước 3 (Mã Ghép đôi + Trạng thái Đang chờ Khôi phục được)** | Xác nhận Bước 2 → Tiếp tục; kiểm thử cả mã 8 ký tự mới + Cài đặt Nâng cao thu gọn VÀ khởi động lại sau khi hết thời gian chờ 404 | Xác minh `Interface Index` & `DNS` ẩn theo mặc định; khi khởi động lại sau hết thời gian chờ, xác minh biểu ngữ Bước 1 *"Phát hiện phiên thiết lập đang dang dở"* tiếp tục mà không cần ghép đôi lại. |
| 4 | **Trình hướng dẫn Máy con Bước 4 (Kiểm tra Sức khỏe 5 điểm Thực tế)** | Hoàn tất Bước 3 (hoặc `--step 4`) | Chờ 3–5s để thăm dò trực tiếp; xác minh các thẻ `Đạt` / `Đang chờ` / `Lỗi` trung thực trên cả 5 mục (Dịch vụ, HTTPS đã ghim, Chính sách có chữ ký, DNS `127.0.0.1:53`, Khay hệ thống) + xuất chẩn đoán đã ẩn thông tin nhạy cảm. |
| 5 | **Giao diện Bảo trì & Sửa chữa** | `.venv\Scripts\python.exe -m agent.maintenance_gui --data-dir C:\Temp\ogk-verify\agent` | Xác minh bảng sức khỏe 5 điểm trực tiếp, nút Sửa chữa và nút đỏ *"Gỡ cài đặt hoàn toàn & Khôi phục DNS"*. |
| 6 | **Trình hướng dẫn Thiết lập Máy chủ (Bước 1–5)** | `.venv\Scripts\python.exe -m backend.scripts.server_gui --state-dir C:\Temp\ogk-verify\server --port 8458` | Đi qua Bước 1–5; xác minh không bật hộp thoại Windows Firewall sớm ở Bước 1, mật khẩu >=10 ký tự ở Bước 2, mạng LAN + ô chọn Tường lửa chỉ Private rõ ràng ở Bước 3, Mã An toàn + SHA-256 đầy đủ ở Bước 4, khởi động HTTPS trực tiếp ở Bước 5. |
| 7 | **Bộ điều khiển Khay hệ thống Máy chủ** | Nhấn *"Chuyển sang Khay hệ thống"* (hoặc `--tray`) | Xác minh thẻ xanh `Đang chạy (HTTPS)`, URL mạng LAN, số lượng thiết bị gia đình, nút Dừng/Khởi động lại, nút Thoát màu đỏ, và đóng cửa sổ (X) vẫn giữ máy chủ chạy trong khay. |
| 8 | **Bản Build Máy chủ Windows Độc lập (AMD64 Gốc)** | `powershell -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 -IncludeAgentPackage` | Xác minh không có cảnh báo `[WARN-NON-X64]` trên AMD64 gốc, `OGK-Server.exe --self-check --no-tk` đạt, và `OGK-Server.exe` khởi động ngoại tuyến khi chưa cài Python. |
