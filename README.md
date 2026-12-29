# OpenGuard Kids (OGK) — Hệ thống hỗ trợ quản lý việc sử dụng máy tính của trẻ em

> *"Công cụ đồng hành, không phải phần mềm theo dõi lén"*

**OpenGuard Kids (OGK)** là hệ thống hỗ trợ phụ huynh quản lý việc sử dụng máy tính của trẻ em (6–11 tuổi) hoàn toàn trong **mạng LAN gia đình/phòng lab**, hướng tới máy con **Windows 10/11 x64 (`AMD64`)** kết hợp Máy chủ Gia đình FastAPI/SQLite đa nền tảng.

Hệ thống thực thi minh bạch các quy tắc: giới hạn thời gian sử dụng hằng ngày, lịch tuần 7×48, kiểm soát ứng dụng theo tên tiến trình và mã băm **SHA-256**, lọc web qua **DNS Proxy cục bộ (`127.0.0.1:53` & `[::1]:53` + SafeSearch)** và **Tiện ích trình duyệt Chrome/Edge** — với cam kết **không chạy ẩn, không chụp màn hình, không ghi phím gõ, không đọc nội dung trang web và không gửi dữ liệu ra máy chủ bên ngoài**.

---

## Tài liệu tham chiếu

- **Tài liệu chính ở thư mục gốc:** [SPEC.md](./SPEC.md) *(đặc tả đề tài)* · [PRIVACY.md](./PRIVACY.md) *(kiểm kê schema dữ liệu & quyền riêng tư)*
- **Tài liệu kỹ thuật & kiểm thử (`docs/`):**
  - [Tiến độ triển khai & nền kiểm thử](./docs/progress.md) · [Báo cáo kiểm toán bảo mật](./docs/audit.md) · [Hệ thống thiết kế giao diện](./docs/design.md) · [Nhật ký bàn giao & chạy thử ARM64](./docs/handoff.md)
  - [Thiết lập môi trường phát triển (Python 3.13 / Windows 10/11 x64)](./docs/windows-development.md)
  - [Kiến trúc Backend & hợp đồng API v1](./backend/SERVER_CORE.md)
  - [Xác thực, mã PIN của trẻ, chứng chỉ TLS & xoay vòng khóa](./docs/auth-and-trust.md)
  - [Dịch vụ Windows OGK-Agent, kênh IPC & ứng dụng khay hệ thống](./agent/SERVICE.md)
  - [Hoạt động ngoại tuyến, hàng đợi, khôi phục tại máy & đếm thời gian](./docs/offline-and-timing.md)
  - [DNS Proxy, SafeSearch & bộ dữ liệu phân loại tên miền](./agent/DNS.md) ([chi tiết bộ dữ liệu](./agent/dns_data/README.md))
  - [Bảng điều khiển, báo cáo & lọc DNS theo nhóm](./docs/v1-dashboards-and-reports.md)
  - [Chặn điều hướng trang lưu cache bằng tiện ích trình duyệt](./docs/extension-navigation-blocking.md)
  - [Vòng đời dữ liệu, lưu giữ 90 ngày, xóa đồng bộ & sao lưu](./docs/lifecycle-and-release.md)
  - [Quy trình đóng gói, nghiệm thu Windows 10/11 x64 & demo 2 thiết bị](./docs/windows-acceptance.md) · [Hướng dẫn nghiệm thu AMD64 (`F-P0-05`)](./docs/windows-amd64-handoff.md)

---

## Cấu trúc mã nguồn & Kiến trúc hệ thống

| Thành phần | Thư mục | Vai trò chính |
| --- | --- | --- |
| **Máy chủ Gia đình (`OGK-Server`)** | `backend/` | Máy chủ FastAPI + Uvicorn chạy **HTTPS/TLS 1.2+ bắt buộc** trên cổng TCP `8008` (`OGK-Server-Setup-<arch>.exe` hoặc `backend.serve`), SQLite WAL, xác thực Argon2id, phiên chống CSRF, `Cache-Control: no-store` cho `/api/v1/*`, ký số chính sách bằng **Ed25519**, mã hóa **AES-GCM** trường định danh/nội dung tự do, hàng đợi lệnh thời gian thực qua **WSS** và nhịp tim 60 giây, tự dọn dữ liệu quá 90 ngày và xóa hồ sơ trẻ đồng bộ. |
| **Cổng Phụ huynh & Góc của con** | `parent-app/`, `child-app/` | Giao diện web cùng nguồn (same-origin HTTPS) tại `/parent/`, `/parent/v1-auth.html`, `/child/` và trang tải cài đặt mạng LAN `/kids/` (phục vụ bộ cài theo kiến trúc `x64`/`arm64`, `OGK-Agent-Windows.zip`, `extension.zip`, `public-trust.zip`). Bộ chọn ngày/giờ tiếng Việt 24h hoạt động hoàn toàn ngoại tuyến (`vi-datetime.js`); bộ token giao diện quản lý tập trung tại `design-system/`. |
| **Dịch vụ máy con (`OGK-Agent`)** | `agent/` | Dịch vụ nền Windows `OGKAgentService` (`LocalSystem`) đảm nhiệm đồng bộ HTTPS/WSS có ghim khóa công khai chứng chỉ (SPKI pin), kiểm tra chữ ký Ed25519, kho cache mã hóa cục bộ gắn **Windows DPAPI (`LocalSystem`)**, đồng hồ tin cậy dùng monotonic clock chống chỉnh lùi giờ, giới hạn thời gian ngày/lịch tuần/nhóm ứng dụng, chặn ứng dụng theo tên & SHA-256, DNS Proxy cục bộ `127.0.0.1:53` & `[::1]:53` + SafeSearch, nhật ký `dns-settings-journal.json` đảm bảo hoàn trả DNS khi gỡ cài đặt, và miễn chặn bất biến các địa chỉ an toàn (`tongdai111.vn`, cổng trường học, chức năng khẩn cấp hệ điều hành). |
| **Ứng dụng khay hệ thống (Child Tray)** | `agent/child_tray.py` | Chạy trong phiên người dùng chuẩn của trẻ, giao tiếp với dịch vụ qua kênh loopback `127.0.0.1:8765` có xác thực phiên. Hiển thị biểu tượng khiên luôn hiện, thời gian còn lại, lý do chặn, báo cáo, lịch sử quy tắc và trạng thái yêu cầu. Nếu biểu tượng khay bị ẩn/mất quá 15 giây, dịch vụ tự ngưng thực thi và dừng an toàn (không chạy ẩn). |
| **Tiện ích trình duyệt** | `browser-extension/` | Tiện ích MV3 cho **Google Chrome** và **Microsoft Edge** dùng mã xác thực theo thiết bị (hạn 12 giờ, tự xóa khi `401`/hết hạn/ngắt kết nối) để đo thời lượng thẻ đang mở theo tên miền, chặn trang nằm trong cache (`webNavigation` + `declarativeNetRequest`) và báo cáo tách biệt lượt chặn trình duyệt với DNS. Không đọc nội dung trang; khi tắt tiện ích, lớp bảo vệ thời gian và DNS vẫn hoạt động. |
| **Đóng gói, Kiểm thử & Hợp đồng dùng chung** | `packaging/`, `shared/`, `frontend-tests/`, `requirements/` | Kịch bản build PyInstaller & Inno Setup 6, bộ cài/cập nhật/gỡ cài đặt sạch cho Windows, hợp đồng dữ liệu Pydantic dùng chung, khóa thư viện tái lập và bộ kiểm thử tự động (`pytest` + Node.js). |

---

## Hướng dẫn khởi chạy nhanh

### 1. Thiết lập môi trường Python 3.13 và chạy kiểm thử tự động

Trên **Windows 10/11 x64** *(mở **PowerShell với quyền Administrator** khi chạy `pytest` vì các bài kiểm thử ACL dùng `SetNamedSecurityInfo` thật của Windows; chạy Node tests ở PowerShell thường để trình duyệt Chrome/Edge headless khởi chạy bình thường)*:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==25.2
.\.venv\Scripts\python.exe -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe design-system/generate.py --check
.\.venv\Scripts\python.exe -m pytest -v
node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs
```

Trên macOS/Linux, thay `py -3.13` bằng `python3.13` và `.\.venv\Scripts\python.exe` bằng `.venv/bin/python`. Xem thêm [docs/windows-development.md](./docs/windows-development.md).

---

### 2. Khởi chạy Máy chủ Gia đình (HTTPS cổng 8008)

- **Cách nhanh nhất (khuyên dùng cho gia đình / demo từ mã nguồn):**
  - Windows: chạy `KhoiDong_ChaMe.bat`
  - macOS / Linux: chạy `./KhoiDong_ChaMe.sh`
  - *(Hoặc chạy trực tiếp `python -m backend.scripts.setup_server --launch`)*
  - Ở lần chạy đầu tiên, hệ thống tự sinh các khóa mã hóa tách biệt bên ngoài kho mã nguồn, yêu cầu đặt mật khẩu phụ huynh (≥10 ký tự), tạo chứng chỉ HTTPS TLS 1.2+ nội bộ và xuất thư mục công khai `public-trust/` (`cert.pem`, `trust.json`, `VERIFICATION.txt`) kèm dấu vân tay SHA-256 để đối chiếu trên máy con. Các lần chạy sau tự dùng lại cơ sở dữ liệu và khóa hiện có.
- **Cách triển khai thủ công cho phòng lab:**

```powershell
$env:MMT_DB_PATH = Join-Path (Get-Location) '.venv\local-data\lab.db'
$env:MMT_DATA_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
$env:MMT_SIGNING_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
.\.venv\Scripts\python.exe -m backend.scripts.database seed
.\.venv\Scripts\python.exe -m backend.scripts.lab_tls --out lab-tls --host localhost --host 127.0.0.1 --host 192.168.1.10 --include-signing-keys
.\.venv\Scripts\python.exe -m backend.serve --cert lab-tls\cert.pem --key lab-tls\key.pem --port 8008
```

---

### 3. Đóng gói bộ cài Windows (`.exe` / `.zip`) và cài đặt lên máy con

Trên máy Windows 10/11 có **Python 3.13 (kèm Tk/Tcl)** và **Inno Setup 6**, sử dụng **hai môi trường ảo sạch riêng biệt** cho Agent và Server:

```powershell
# 1. Build OGK-Agent (gói ZIP + bộ cài đồ họa OGK-Agent-Setup-<arch>.exe):
py -3.13 -m venv C:\Temp\ogk-agent-venv
powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 `
  -Python C:\Temp\ogk-agent-venv\Scripts\python.exe -RequireInstaller

# 2. Build OGK-Server (đóng gói kèm bộ cài Agent phục vụ trang /kids/):
py -3.13 -m venv C:\Temp\ogk-server-venv
powershell -ExecutionPolicy Bypass -File packaging/build-server-windows.ps1 `
  -Python C:\Temp\ogk-server-venv\Scripts\python.exe -IncludeAgentPackage -RequireInstaller
```

**Vai trò các công cụ cài đặt & đóng gói:**
- `OGK-Server-Setup-<arch>.exe` / `OGK-Agent-Setup-<arch>.exe`: bộ cài đồ họa Inno Setup 6 dành cho người dùng cuối (không cần cài Python hay Node.js trên máy đích).
- `KhoiDong_ChaMe.bat` / `KhoiDong_ChaMe.sh`: khởi tạo và chạy Máy chủ Gia đình trực tiếp từ mã nguồn Python 3.13.
- `packaging/CaiDat_MayCon.bat`: trình trợ giúp quản trị đi kèm trong `OGK-Agent-Windows.zip` cho cài đặt, cập nhật, ghép đôi và gỡ cài đặt sạch.
- `packaging/install-windows.ps1` & `packaging/update-windows.ps1`: tập lệnh cài đặt/cập nhật/gỡ cài đặt quản lý NTFS ACL, dịch vụ `OGKAgentService`, phiên bản hóa (`active-release.txt`), bảo toàn `%ProgramData%\OGK-Agent` khi nâng cấp và hoàn trả DNS/DoH khi gỡ.

**Cài đặt hướng dẫn từ gói đã build (hoặc nâng cấp an toàn):**

```powershell
powershell -ExecutionPolicy Bypass -File packaging/install-windows.ps1 -TrustDir C:\OGK\public-trust
# Cập nhật giữ nguyên dữ liệu ghép đôi (%ProgramData%\OGK-Agent):
powershell -ExecutionPolicy Bypass -File packaging/install-windows.ps1 -Mode Update
```

**Các lệnh quản trị nâng cao của `OGK-Agent.exe`:**
- **Xoay vòng chứng chỉ TLS / khóa ký số:** `OGK-Agent.exe trust --config ... --bundle ... [--ca-file ...] [--replace]` ([docs/auth-and-trust.md](./docs/auth-and-trust.md))
- **Khôi phục ngoại tuyến tại máy:** `OGK-Agent.exe recover --trusted-time <UTC-ISO> [--policy <envelope.json>]` ([docs/offline-and-timing.md](./docs/offline-and-timing.md))
- **Gỡ cài đặt sạch & khôi phục DNS:** dùng *Windows Installed Apps* (`unins000.exe`), `OGK-Agent.exe maintenance`, hoặc `install-windows.ps1 -Mode Uninstall` (tự khôi phục DNS IPv4/IPv6 gốc và cấu hình DoH của Chrome/Edge từ `dns-settings-journal.json` trước khi xóa dữ liệu; trả mã thoát `2` nếu không khôi phục được).

---

### 4. Cài đặt Tiện ích trình duyệt (Chrome & Edge)

1. Mở `chrome://extensions` hoặc `edge://extensions`, bật **Chế độ nhà phát triển (Developer mode)** và chọn **Tải tiện ích đã giải nén** trỏ tới thư mục `C:\Program Files\OGK-Agent\_internal\extension` *(hoặc `browser-extension/` khi phát triển, hoặc giải nén `extension.zip` từ `/kids/`)*.
2. Xác nhận chứng chỉ HTTPS gia đình đã được tin cậy trên máy con và đã đặt **mã PIN thiết bị** trong Cổng phụ huynh (`/parent/`).
3. Mở `https://<LAN-IP>:8008/child/`, đăng nhập bằng mã PIN thiết bị và nhấn **Kết nối tiện ích trình duyệt**.

---

## Hiện trạng kiểm thử & Giới hạn đã ghi nhận

- **Chẩn đoán đa nền tảng (không phải Windows):** `python -m agent.service_cli --diagnostic` *(môi trường thực thi mục tiêu là dịch vụ Windows `OGKAgentService` trên Windows 10/11 x64)*.
- **Trạng thái kiểm thử hiện tại:**
  - **Kiểm thử tự động từ mã nguồn:** Đã chạy đầy đủ `578` bài kiểm thử Python (`pytest`) và `57/57` bài kiểm thử Node.js (bao gồm trình duyệt **Chrome & Edge thật**) trên Windows 11 x64 và macOS.
  - **Tích hợp 2 máy ảo Windows 11 ARM64:** Đã chạy kiểm chứng bộ cài đồ họa `.exe`, kết nối LAN HTTPS/WSS, dò máy chủ UDP 8890 và các luồng bảo vệ chính (chi tiết tại [docs/handoff.md](./docs/handoff.md)).
  - **Cổng nghiệm thu cuối trên Windows 10/11 `AMD64` gốc (`F-P0-05`) hiện vẫn đang thực hiện (OPEN):** Xem danh sách kiểm tra M1–M6 tại [docs/windows-amd64-handoff.md](./docs/windows-amd64-handoff.md) và [docs/windows-acceptance.md](./docs/windows-acceptance.md).
- **Giới hạn hiện tại (nêu trung thực theo phạm vi đồ án):**
  - **Chưa ký số Authenticode:** Các tệp thực thi `.exe` đóng gói từ PyInstaller / Inno Setup chưa có chữ ký số thương mại (`NotSigned`), nên trên máy Windows 11 đang bật **Smart App Control** (`VerifiedAndReputableDesktop`) có thể bị chính sách Code Integrity chặn (Event ID `3077`/`3033`); trong giai đoạn thử nghiệm cần chạy trong môi trường Windows 10/11 x64 thử nghiệm hoặc máy ảo cách ly thay vì tắt Smart App Control trên máy cá nhân.
  - Khi Windows khóa màn hình gốc (`LockWorkStation`), các chức năng khẩn cấp của hệ điều hành vẫn giữ nguyên nhưng không thể mở trình duyệt trên cùng máy đó để vào web hỗ trợ (cần thiết bị dự phòng khi khẩn cấp).
  - Lớp lọc DNS cục bộ + quản lý Secure DNS của Chrome/Edge áp dụng cho trình duyệt khai báo trong mạng LAN, không cam kết ngăn chặn VPN bên thứ ba hoặc trình khách DoH tùy chỉnh bên ngoài.
  - Khay hệ thống gốc (Tk) mở nhanh Cổng của con (`/child/`) cho các yêu cầu có cấu trúc theo ứng dụng/trang web để giữ giao diện khay gọn nhẹ và đồng nhất.
