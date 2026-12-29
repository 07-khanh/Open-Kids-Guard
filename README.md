# OpenGuard Kids (OGK)

> *"Công cụ đồng hành, không phải phần mềm theo dõi lén"*

Hệ thống hỗ trợ phụ huynh quản lý việc sử dụng máy tính của trẻ em (6–11 tuổi) trong **mạng LAN gia đình**, hỗ trợ máy con **Windows 10/11 x64 (`AMD64`)**.

- **Minh bạch:** Biểu tượng khay luôn hiển thị, giải thích rõ lý do chặn, cùng xem báo cáo và cho phép trẻ gửi yêu cầu.
- **Quyền riêng tư:** Lưu toàn bộ dữ liệu tại máy chủ LAN nội bộ — không chụp màn hình, không ghi phím gõ, không đọc nội dung trang web, không gửi dữ liệu ra ngoài.
- **Kiểm soát chính:** Hạn mức ngày, lịch tuần 7×48, chặn/giới hạn ứng dụng theo tên & SHA-256, lọc web qua DNS Proxy (`127.0.0.1:53`) + SafeSearch + Tiện ích Chrome/Edge, luôn mở địa chỉ an toàn (`tongdai111.vn`, trường học).

---

## Cấu trúc mã nguồn

| Thư mục / Tệp | Chức năng |
| --- | --- |
| `backend/` | Máy chủ Gia đình FastAPI + SQLite WAL (HTTPS/TLS 1.2+ cổng `8008`, WSS, ký chính sách Ed25519, mã hóa AES-GCM). |
| `agent/` | Dịch vụ nền Windows `OGKAgentService` (`LocalSystem`), DNS Proxy cục bộ, chặn ứng dụng SHA-256 và ứng dụng khay `Child Tray`. |
| `parent-app/`, `child-app/` | Giao diện web **Cổng Phụ huynh** (`/parent/`), **Góc của con** (`/child/`) và trang cài đặt máy con (`/kids/`). |
| `browser-extension/` | Tiện ích Chrome & Edge (MV3) đo thời lượng theo tên miền và chặn trang lưu trong cache. |
| `packaging/` | Bộ đóng gói PyInstaller & Inno Setup 6 (`OGK-Server-Setup-*.exe`, `OGK-Agent-Setup-*.exe`), cài đặt/cập nhật/gỡ sạch. |
| `shared/`, `design-system/` | Hợp đồng dữ liệu dùng chung và bộ token thiết kế giao diện. |
| `frontend-tests/`, `requirements/` | Kiểm thử tự động (Node.js) và danh sách thư viện cố định cho Python 3.13. |
| `KhoiDong_ChaMe.bat` / `.sh` | Khởi chạy nhanh Máy chủ Gia đình từ mã nguồn. |

---

## Khởi chạy nhanh

### 1. Chạy Máy chủ Gia đình (HTTPS cổng `8008`)
- **Bộ cài đồ họa (khuyên dùng):** Chạy `OGK-Server-Setup-x64.exe` và hoàn tất Trình thiết lập 5 bước.
- **Từ mã nguồn (Python 3.13):** Chạy `KhoiDong_ChaMe.bat` (Windows) hoặc `./KhoiDong_ChaMe.sh` (macOS/Linux).

### 2. Cài đặt trên máy con Windows
1. Mở `https://<IP-LAN>:8008/kids/` trên máy con, tải `OGK-Agent-Setup-x64.exe` và `public-trust.zip`.
2. Chạy bộ cài với quyền Quản trị viên, đối chiếu vân tay **SHA-256** chứng chỉ và nhập mã ghép đôi 8 ký tự từ `/parent/`.
3. Nạp tiện ích `C:\Program Files\OGK-Agent\_internal\extension` trên Chrome/Edge, đăng nhập `/child/` bằng mã PIN thiết bị để kết nối.

### 3. Build bộ cài & chạy kiểm thử (dành cho phát triển)

```powershell
# Cài thư viện và kiểm thử (chạy pytest trong PowerShell Administrator; Node tests trong PowerShell thường)
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.\.venv\Scripts\python.exe -m pytest -v
node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs

# Đóng gói Agent & Server (dùng 2 venv sạch riêng biệt, cần Inno Setup 6)
powershell -ExecutionPolicy Bypass -File packaging/build-windows.ps1 -RequireInstaller
powershell -ExecutionPolicy Bypass -File packaging/build-server-windows.ps1 -IncludeAgentPackage -RequireInstaller
```

---

## Tài liệu & Trạng thái kiểm thử

- **Tài liệu chính:** [SPEC.md](./SPEC.md) · [PRIVACY.md](./PRIVACY.md) · [Kiến trúc Backend](./backend/SERVER_CORE.md) · [Dịch vụ Agent](./agent/SERVICE.md) · [DNS Proxy](./agent/DNS.md)
- **Tài liệu vận hành & kiểm toán (`docs/`):** [Tiến độ](./docs/progress.md) · [Kiểm toán bảo mật](./docs/audit.md) · [Thiết kế](./docs/design.md) · [Xác thực & TLS](./docs/auth-and-trust.md) · [Ngoại tuyến & Thời gian](./docs/offline-and-timing.md) · [Tiện ích trình duyệt](./docs/extension-navigation-blocking.md) · [Vòng đời 90 ngày](./docs/lifecycle-and-release.md) · [Nghiệm thu Windows x64](./docs/windows-amd64-handoff.md)
- **Trạng thái hiện tại:** Đã hoàn tất kiểm thử tự động từ mã nguồn trên Windows 11 x64 (`578` Pytest, `57/57` Node Chrome & Edge) và tích hợp 2 VM trên ARM64 ([docs/handoff.md](./docs/handoff.md)). Cổng nghiệm thu cuối trên Windows x64 gốc (`F-P0-05`) đang hoàn tất; bộ cài `.exe` chưa ký số Authenticode nên có thể bị Windows 11 Smart App Control chặn ở môi trường bật kiểm soát nghiêm ngặt.
