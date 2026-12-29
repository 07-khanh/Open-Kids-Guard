# OpenGuard Kids — Bàn giao Nghiệm thu Windows 10/11 `AMD64` gốc Giai đoạn 5B (`F-P0-05`)

> **Trạng thái cổng phát hành:** **`F-P0-05` đang OPEN.** **Không** gắn thẻ phát hành (tag release), gộp vào `main`, hay tuyên bố ứng dụng sẵn sàng phát hành cho đến khi mọi hạng mục kiểm tra `AMD64` gốc bắt buộc bên dưới (bản dựng x64 sạch + các bộ kiểm thử tự động + **M1–M6**) được thực thi kèm bằng chứng ghi nhận và ký xác nhận trong [docs/windows-acceptance.md](./windows-acceptance.md).
>
> **Mốc nền Giai đoạn 5A hiện tại (`feature/setup-onboarding`):** Giai đoạn 5A Bước 1–4 đã khắc phục an toàn luồng của Agent & đồng bộ trực tuyến/ngoại tuyến (`P5-P0-02`, `P5-P1-01`, `P5-P2-01`, `P5-P2-04`), tương đồng DNS/Tiện ích mở rộng, xử lý yêu cầu & độ chính xác báo cáo (`P5-P1-03`, `P5-P1-04`, `P5-P1-07`, `P5-P2-07`), xác thực Web/Tiện ích mở rộng, trạng thái & `Cache-Control: no-store` (`P5-P1-08`, `P5-P2-02`, `P5-P2-06`, `P5-P2-08`), bộ chọn ngày/giờ 24h tiếng Việt độc lập với locale (`vi-datetime.js`), cùng khôi phục DNS khi gỡ cài đặt, đóng gói Server/Agent trên venv sạch, vòng đời `active-release.txt` & thứ tự yêu cầu trên khay hệ thống trẻ em (`P5-P1-02`, `P5-P1-05`, `P5-P2-05`, `P5-P1-06`). Các bản dựng thử nghiệm nhanh và kiểm thử tích hợp hai máy ảo trên Windows 11 **ARM64** được ghi nhận trong [docs/handoff.md](./handoff.md); **chúng không đóng được `F-P0-05`**.

---

## 1. Môi trường Windows bắt buộc & Điều kiện tiên quyết

- **Phần cứng / Hệ điều hành (Bắt buộc):** Máy **Intel hoặc AMD x64 (`AMD64`)** gốc chạy **Windows 11 x64** và/hoặc **Windows 10 x64**. *(Không sử dụng giả lập ARM64; `run-windows-acceptance.ps1` KHÔNG được phát ra `[WARN-NON-X64]`.)*
- **Yêu cầu hai thiết bị:** Hai thiết bị trẻ em Windows x64 đã đăng ký (hai máy tính hoặc hai máy ảo x64) trên cùng mạng LAN riêng tin cậy với một máy chủ phụ huynh HTTPS (`KhoiDong_ChaMe.bat` trên máy phụ huynh hoặc máy ảo riêng).
- **Phần mềm tiên quyết (x64):**
  - **Python 3.13 x64** có bật **Tk/Tcl** (`winget install Python.Python.3.13 --architecture x64`).
  - **Node.js LTS x64** (`winget install OpenJS.NodeJS.LTS --architecture x64`).
  - **Google Chrome** và **Microsoft Edge** (bản ổn định x64 hiện hành — bắt buộc có *cả hai* trình duyệt).
  - **Git for Windows**.
- **Tài khoản kiểm thử & Cô lập dữ liệu (Không dùng dữ liệu trẻ em thật):**
  - Một tài khoản Quản trị viên (ví dụ `ogk-admin`) để cài đặt, biên dịch và chạy các bộ kiểm thử có quyền nâng cao.
  - Một tài khoản cục bộ **tiêu chuẩn không phải Quản trị viên** `child-test` (chỉ thuộc nhóm `Users`, **không bao giờ** thuộc `Administrators`) cho kiểm thử desktop tương tác và chứng minh từ chối ACL thực tế của hệ điều hành.
  - **Chỉ dùng cơ sở dữ liệu backend kiểm thử dùng một lần** (không bao giờ dùng cơ sở dữ liệu cá nhân hay sản xuất).
  - Nếu dùng máy ảo, hãy tạo snapshot trước khi bắt đầu (`S0-clean` trước khi cài đặt, `S1-built` sau khi biên dịch, `S2-enrolled` sau khi đăng ký thiết bị).

---

## 2. Thiết lập SSH từ xa tùy chọn (Giảm thao tác gõ lệnh thủ công)

Nếu bạn muốn coding agent (hoặc người vận hành từ xa trên mạng LAN) chạy tự động các giai đoạn không cần giao diện gồm biên dịch, cập nhật, `Preflight`, `Service`, `Retention`, `Tests`, `DNS`, `RapidAdd15m`, `ClockTamper` và `DnsRollback`, hãy chạy một lần trong PowerShell có quyền Quản trị viên:

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Start-Service sshd; Set-Service -Name sshd -StartupType Automatic
New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell `
  -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force | Out-Null
Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | Set-NetConnectionProfile -NetworkCategory Private
# Paste authorized ed25519 public key into C:\ProgramData\ssh\administrators_authorized_keys, then:
icacls.exe C:\ProgramData\ssh\administrators_authorized_keys /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F'
Restart-Service sshd
```

> **Giới hạn Session 0:** OpenSSH chạy trong Session 0 (không tương tác). **Luôn** chạy `AppBlock`, `Acls`, `CaiDat_MayCon.bat` và các kiểm tra trình duyệt/khay hệ thống từ một **phiên desktop tương tác** (đăng nhập trực tiếp trên console/RDP với tư cách người dùng desktop, mở cửa sổ PowerShell nâng cao khi cần).

---

## 3. Trình tự lệnh biên dịch, khởi chạy máy chủ & Nghiệm thu tự động

### Bước 1 — Checkout đúng bản sửa đổi & Biên dịch tạo phẩm `AMD64` gốc trên Venv sạch
Trong cửa sổ PowerShell nâng cao trên máy kiểm thử `AMD64` gốc (đã cài Python 3.13 x64, Node.js LTS x64 và Inno Setup 6):

```powershell
git clone https://github.com/07-khanh/Open-Kids-Guard.git C:\OGK\MMT-Project
Set-Location C:\OGK\MMT-Project
git checkout feature/setup-onboarding
git rev-parse --short HEAD

# Verify native AMD64 & Python 3.13 x64
$env:PROCESSOR_ARCHITECTURE  # Must print: AMD64

# 1. Build OGK-Agent in a brand-new, isolated venv
py -3.13 -m venv C:\Temp\ogk-x64-agent-venv
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1 `
  -Python C:\Temp\ogk-x64-agent-venv\Scripts\python.exe -RequireInstaller

# 2. Build OGK-Server in a separate brand-new, isolated venv (bundling Agent packages for /kids/)
py -3.13 -m venv C:\Temp\ogk-x64-server-venv
powershell -ExecutionPolicy Bypass -File packaging\build-server-windows.ps1 `
  -Python C:\Temp\ogk-x64-server-venv\Scripts\python.exe -IncludeAgentPackage -RequireInstaller
```
**Kết quả kỳ vọng:** `exit 0` cho cả hai bản dựng; `design-system/generate.py --check` (`17 files`); `dist\OGK-Agent\OGK-Agent.exe self-check` đạt; `dist\OGK-Server\OGK-Server.exe --self-check --no-tk` thoát `0` (xác minh `vi-datetime.js` & `browser-extension/worker.js`); PE machine `0x8664` (`AMD64`); tạo ra các tệp đóng gói: `OGK-Agent-Setup-x64.exe`, `OGK-Agent-Windows.zip`, `OGK-Server-Setup-x64.exe`, `OGK-Server-Windows-x64.zip` (kèm `.sha256` & CSV); hoàn toàn không có `.db`, `secrets.json`, khóa hay nhật ký nào bên trong `dist\`.

> **Smart App Control (Windows 11):** Ký số Authenticode được hoãn lại sau phát hành (`NotSigned`). Trên các máy chủ Windows 11 đang bật cưỡng chế Smart App Control (`VerifiedAndReputableDesktop`), các tệp nhị phân PyInstaller/Inno Setup chưa ký số sẽ bị Code Integrity chặn (Event ID `3077`/`3033`). **Không tắt Smart App Control trên máy cá nhân**; hãy chạy đóng gói, các bộ kiểm thử nghiệm thu và M1–M6 bên trong các máy ảo Windows `AMD64` gốc cô lập (tắt Smart App Control bên trong máy ảo).

Để chạy bộ kiểm thử tự động ở Bước 4 (hoặc chạy `pytest` trực tiếp từ mã nguồn trên Windows), hãy tạo `.venv` với đầy đủ các gói đã khóa phiên bản và **luôn chạy `pytest` từ PowerShell nâng cao (Administrator)** vì các bài kiểm thử `WindowsProtectedFiles` xác minh DACL thực tế cho `SYSTEM` + `Administrators` thông qua `SetNamedSecurityInfo`:
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\backend.txt -r requirements\windows-agent.txt -r requirements\dev.txt
```

### Bước 2 — Khởi chạy Backend HTTPS cô lập trên mạng LAN tin cậy
Trên máy phụ huynh (hoặc thư mục dùng một lần riêng biệt trên mạng LAN):

```powershell
# Provisions distinct keys + local TLS 1.2+ cert + public-trust\ outside the repo
# Prompts once for a >=10-character test parent password (do not reuse personal passwords)
.\KhoiDong_ChaMe.bat
```
Ghi lại URL HTTPS mạng LAN được in ra (`https://<LAN-IP>:8008`), dấu vân tay SHA-256 của chứng chỉ và thư mục `public-trust\` (`cert.pem`, `trust.json`, `VERIFICATION.txt`). Xác minh `https://<LAN-IP>:8008/kids/` cung cấp `OGK-Agent-Windows.zip` và `public-trust.zip`.

### Bước 3 — Cài đặt có hướng dẫn sạch & Đăng ký thiết bị (Desktop tương tác)
1. Tạo tài khoản tiêu chuẩn không phải Quản trị viên `child-test` (nếu chưa có):
   ```powershell
   net user child-test /add *
   ```
2. Trên Thiết bị trẻ em #1 (phiên desktop không nâng cao), tải xuống/giải nén `OGK-Agent-Windows.zip` từ `https://<LAN-IP>:8008/kids/` (hoặc sao chép `dist\OGK-Agent-Windows.zip`) rồi **nhấp đúp `CaiDat_MayCon.bat`**.
3. Chấp nhận hộp thoại UAC, xác minh dấu vân tay SHA-256 của chứng chỉ ngoài băng (out-of-band) trong trình hướng dẫn thiết lập, nhập mã ghép nối có hiệu lực 10 phút từ `/parent/` và phát hành Chính sách `v1` trong `/parent/` (đặt hạn mức hằng ngày rộng rãi, ví dụ `480 min`, và mở lịch biểu trong lúc chạy các bộ kiểm thử tự động; bật Google & Bing SafeSearch; giữ `games`/`social` = `ask`, `age_inappropriate` = `block`, `education`/`entertainment`/`unclassified` = `allow`).
4. Xác nhận `OGKAgentService` được cài đặt tại `C:\Program Files\OGK-Agent` (không bao giờ nằm trong thư mục người dùng có quyền ghi), `sc.exe qfailureflag OGKAgentService` hiển thị `FALSE` (`0`), và biểu tượng chiếc khiên xuất hiện rõ trên khay hệ thống.
5. Xác minh nâng cấp an toàn với khóa tệp vẫn bảo toàn `%ProgramData%\OGK-Agent`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1 -Mode Update -UseVersionedRelease -SkipWizard
   ```

### Bước 4 — Bộ kiểm thử nghiệm thu tự động Khối 1 (PowerShell nâng cao tương tác)
Giữ màn hình desktop ở trạng thái mở khóa với `OGKAgentService` + ứng dụng đồng hành khay hệ thống đang hiển thị:

```powershell
$Ev1 = "C:\OGK\evidence\amd64-block1"
powershell -ExecutionPolicy Bypass -File packaging\run-windows-acceptance.ps1 -Stage All -OutputDir $Ev1
```
**Bao gồm:** `Preflight` (`AMD64` gốc, phiên bản OS/Chrome/Edge, kiểm tra AST toàn bộ 5 tệp `.ps1`, `self-check`), `Service` (`LocalSystem`, `icacls`, không còn `bootstrap.json`, cô lập DPAPI `LocalSystem`), `DNS` (trực tiếp 3 tập mẫu + SafeSearch + NT6 `tongdai111.vn` + đối chiếu nhật ký chẩn đoán), `Retention` (CSDL 90 ngày dùng một lần), và `Tests` (`pip check`, toàn bộ `578` `pytest` trên Windows, toàn bộ `57` bài kiểm thử Node khi đã cài Chrome & Edge).

> **Lưu ý về kết quả DNS tên miền giáo dục:** Phân biệt rõ **chặn nhầm** (`REFUSED` từ `OGKAgentService`, bắt buộc bằng **`0/20`**) với lỗi **`SERVFAIL` tạm thời từ trình phân giải ISP/LAN thượng nguồn**. Nếu một tên miền bên ngoài trả về `SERVFAIL` tạm thời (không phải `REFUSED`), hãy kiểm tra trực tiếp với trình phân giải thượng nguồn (`nslookup <domain> <upstream-ip>`) và chạy lại `-Stage DNS` một lần.

### Bước 5 — Bộ kiểm thử nghiệm thu tự động Khối 2 (PowerShell nâng cao trên Desktop tương tác)
**BẮT BUỘC chạy từ cửa sổ PowerShell trên desktop tương tác** (không qua SSH Session 0) để `AppBlock` khởi chạy `game.exe` trong Session 1 và `Acls` chạy kiểm tra OS thực tế dưới tài khoản `child-test`:

```powershell
$Ev2 = "C:\OGK\evidence\amd64-block2"
powershell -ExecutionPolicy Bypass -File packaging\run-windows-block2.ps1 -Stage All -OutputDir $Ev2
```
*(Hệ thống sẽ hỏi mật khẩu phụ huynh kiểm thử một cách an toàn; đối với các lần chạy lại qua SSH không tương tác cho các giai đoạn không dùng GUI như `RapidAdd15m`, `ClockTamper` hoặc `DnsRollback`, bạn có thể đặt tạm `$env:OGK_TEST_PARENT_PW` trong shell — biến này sẽ bị xóa trong khối `finally`.)*

**Bao gồm (kèm các hạng mục ưu tiên còn tồn đọng):**
- `RapidAdd15m`: 6 lần cấp nhanh `+15m` (`6/6 applied`, `0` lỗi, `<= 5 s`).
- `Acls`: Lỗi `Access Denied` thực tế của OS dưới người dùng tiêu chuẩn `child-test` trên cả `C:\Program Files\OGK-Agent` và `C:\ProgramData\OGK-Agent`.
- `AppBlock`: Đồng bộ chính sách trong Session 1 tương tác (`<= 60 s`), chấm dứt tệp `game.exe` đã đổi tên theo SHA-256 (`<= 10 s`), và vô hiệu hóa bộ đệm mã băm khi thay thế tệp nhị phân (`v2` được phép chạy). Đồng thời kiểm thử tệp thực thi đổi tên có chứa khoảng trắng/ký tự Unicode (xác minh trực tiếp `F-P0-02`).
- `Visibility`: **Xác minh trực tiếp bản sửa lỗi dừng do mất hiển thị `8dca802`** — sống sót qua khởi động lại Explorer, tắt ứng dụng đồng hành → dịch vụ dừng trong **`<= 20 s` (kỳ vọng `~16 s`)**, SCM **không** khởi động lại sau 10 s, và DNS được khôi phục khỏi `127.0.0.1`.
- `ClockTamper`: Lùi đồng hồ `-3h` vẫn giữ nguyên hạn mức đã dùng (`used_before == used_after`), khôi phục đồng hồ thật và tải lên `SecurityEvent` loại `clock_rollback`.
- `DnsRollback`: Dừng dịch vụ có trật tự khôi phục DNS card mạng và chính sách `DnsOverHttpsMode` của Chrome/Edge.

---

## 4. Giai đoạn 5B — Danh sách kiểm tra nghiệm thu Windows 10/11 x64 gốc (M1–M6)

Thực thi mọi cổng **M1–M6** trên các máy/máy ảo Windows 10/11 `AMD64` gốc sạch (snapshot `S0-clean` -> `S1-built` -> `S2-enrolled`) chỉ sử dụng dữ liệu kiểm thử tổng hợp. **Không** kiểm thử trên dữ liệu sản xuất/cá nhân hoặc giả lập ARM64.

### M1 — Cài đặt sạch, Ràng buộc tin cậy, Tiện ích mở rộng Chrome & Edge (`F2.3`, `F2.5`, `F-P0-04`, `P5-P1-03`, `P5-P2-02`)
- **Điều kiện trước:** Máy phụ huynh x64 sạch + Thiết bị trẻ em #1 x64 sạch (`S0-clean`), tài khoản không phải Admin `child-test`, đã cài Chrome x64 và Edge x64, không yêu cầu Python/Node trên máy đích cài đặt.
- **Tạo phẩm:** `OGK-Server-Setup-x64.exe`, `OGK-Agent-Setup-x64.exe` (tải qua `/kids/`), `C:\Program Files\OGK-Agent\_internal\extension` (hoặc `/kids/extension.zip`), `public-trust.zip`.
- **Thao tác:**
  1. Chạy `OGK-Server-Setup-x64.exe` trên máy phụ huynh, hoàn tất trình hướng dẫn thiết lập lần đầu, xác minh `https://<LAN-IP>:8008/parent/` và `/kids/` (`Cache-Control: no-store` trên `/api/v1/*`, `/kids/` nhận diện đúng `x64` và cung cấp `OGK-Agent-Setup-x64.exe` khớp SHA-256).
  2. Xác minh bộ chọn ngày/giờ trên Edge (locale `en-US`): mục Báo cáo `Tùy chỉnh` và hộp thoại Tổng quan `Cho phép ngoài lịch` hiển thị `dd/mm/yyyy` và giờ 24h `HH:mm` (không có `mm/dd/yyyy`, không có `AM/PM`, không có lỗi HTTP 422 thô).
  3. Trên Thiết bị trẻ em #1, cài `OGK-Agent-Setup-x64.exe` (và xác minh riêng `CaiDat_MayCon.bat` từ `OGK-Agent-Windows.zip`), xác nhận dấu vân tay SHA-256 của chứng chỉ ngoài băng, ghép nối thiết bị và phát hành Chính sách `v1`.
  4. Nạp tiện ích mở rộng đóng gói sẵn trên **cả** Chrome và Edge, đăng nhập tại `/child/` bằng mã PIN thiết bị và kiểm thử: (a) disk cache, memory cache, BFCache Back/Forward và chuyển hướng tab đang mở sang `blocked.html`; (b) tương đồng giữa DNS và Tiện ích mở rộng (`UNCLASSIFIED=block` + `EDUCATION=allow` vẫn giữ các trang giáo dục truy cập được); (c) SafeSearch trên Google & Bing; (d) `tongdai111.vn` được miễn trừ kể cả khi bị chặn tường minh; (e) chính sách hết hạn xóa quy tắc DNR mà không xóa thông tin xác thực 12 giờ còn hạn và tự khôi phục khi kết nối lại máy chủ; (f) không có popup ứng dụng đồng hành trùng lặp khi đã kết nối, có đúng một popup dự phòng khi tắt tiện ích hoặc dùng InPrivate.
- **Kết quả kỳ vọng:** Cả hai trình cài đặt thoát `0` không lóe cửa sổ console; `OGKAgentService` (`LocalSystem`) & biểu tượng khay hệ thống hiển thị chạy sạch; cả Chrome và Edge thực thi chặn trang lưu đệm giống hệt nhau, không rò rỉ đường dẫn/truy vấn URL; Khay hệ thống trẻ em hiển thị Online nhất quán với Bảng điều khiển phụ huynh.
- **Bằng chứng cần thu thập:** Mã thoát trình cài đặt, mã băm SHA-256, `sc.exe qc OGKAgentService`, đầu ra `icacls`, ảnh chụp màn hình `/kids/`, bộ chọn ngày trên Edge `en-US`, URL/giao diện `blocked.html` trên Chrome & Edge, Báo cáo hoạt động phụ huynh hiển thị lượt chặn `browser_navigation` tách biệt với số đếm kỹ thuật `dns_filter`.
- **Tiêu chí PASS / FAIL:** Chỉ PASS khi TẤT CẢ các mục con đều đạt trên `AMD64` gốc ở cả Chrome và Edge, không rò rỉ đường dẫn/truy vấn và không có lỗi chưa xử lý; bất kỳ lỗi âm thầm, nhận sai kiến trúc hay lệch giữa DNS/Tiện ích mở rộng nào đều là FAIL.
- **Khôi phục:** Đưa máy ảo trẻ em về snapshot `S0-clean` (hoặc chạy gỡ cài đặt sạch M6) nếu quá trình đăng ký bị ngắt giữa chừng.

### M2 — Cảnh báo hạn mức, Khóa tự động, Điều khiển từ xa, Ranh giới lịch biểu & Yêu cầu trẻ em (`F1.1`, `F1.2`, `F1.4`, `P5-P1-04`, `P5-P2-01`)
- **Điều kiện trước:** Thiết bị trẻ em #1 đã đăng ký (`S2-enrolled`), đăng nhập bằng `child-test`, Bảng điều khiển phụ huynh đang mở trên máy phụ huynh.
- **Tạo phẩm:** `OGK-Agent.exe` (`AMD64`) đã cài đặt, `OGK-Server.exe` (`AMD64`), cổng Web Phụ huynh & Trẻ em.
- **Thao tác:**
  1. Phát hành hạn mức kiểm thử 3 phút (`180s`), chờ cảnh báo 1 phút và thông báo giải thích tiếng Việt 3 giây trước khi khóa, xác nhận Windows khóa gốc đúng mốc `180s` (không xảy ra lỗi sập `AttributeError`).
  2. Mở khóa & gửi lệnh `+15m` (`add_15m`) từ Bảng điều khiển phụ huynh; tạm ngắt mạng LAN ngắn hoặc xác minh cả Khay hệ thống trẻ em và bộ thực thi đều phản ánh `+900s` mà không cộng đúp; xác nhận các cảnh báo được kích hoạt lại.
  3. Thiết lập ranh giới lịch biểu tuần (hoặc thời hạn hộp thoại `Cho phép ngoài lịch`); xác minh cảnh báo trước 5 phút/1 phút, thời gian ân hạn 60 giây lưu công việc khi siết chặt trực tiếp, và khóa trong `<= 5 s` sau mốc ranh giới.
  4. Gửi lệnh từ xa `Khóa ngay` và `Mở khóa`; đo độ trễ đầu cuối.
  5. Gửi các yêu cầu có cấu trúc từ Web Trẻ em (khiếu nại trang web, khiếu nại ứng dụng, xin thêm +15m, tin nhắn giới hạn trang/giờ giới nghiêm) và xác minh thứ tự mới nhất trước trên Khay hệ thống trẻ em, Web Trẻ em và Hộp thư phụ huynh; phê duyệt/từ chối từ Hộp thư phụ huynh và xác nhận chính sách/lệnh tạo ra thực sự có hiệu lực trên Thiết bị trẻ em #1.
- **Kết quả kỳ vọng:** Khóa hạn mức chính xác tại `180s`, khóa lịch biểu `<= 5 s`, khóa/mở khóa từ xa `<= 5 s`, `+15m` phản ánh nhất quán giữa Khay hệ thống và Agent, yêu cầu trên Khay hệ thống trẻ em xếp mới nhất trước, các yêu cầu tên miền/ứng dụng/thời gian được phê duyệt tự động có hiệu lực.
- **Bằng chứng cần thu thập:** Độ trễ đo được (ms/s), ảnh chụp màn hình cảnh báo 1 phút / thông báo trước khi khóa / thứ tự yêu cầu trên Khay hệ thống trẻ em / quyết định Hộp thư phụ huynh + nhật ký kiểm toán, trích đoạn `startup-diagnostics.log`.
- **Tiêu chí PASS / FAIL:** PASS nếu hạn mức khóa sạch đúng hạn, lệnh lịch biểu/khẩn cấp áp dụng `<= 5 s`, không cấp đúp thời gian và mọi loại yêu cầu được áp dụng/từ chối chính xác; mọi sự cố sập, bỏ lỡ khóa hoặc đảo ngược thứ tự Khay hệ thống đều là FAIL.
- **Khôi phục:** Phát hành hạn mức rộng rãi (`480 min`) và mở lịch biểu qua `/parent/` (hoặc dùng `OGK-Agent.exe recover` cục bộ nếu bị khóa khi ngoại tuyến).

### M3 — Độ chính xác đo thời gian thực 1 giờ & Kiểm soát ứng dụng (`F1.3`, `P5-P0-02`, `P5-P1-08`, `P5-P2-04`)
- **Điều kiện trước:** Thiết bị trẻ em #1 (`S2-enrolled`) đăng nhập bằng `child-test`, hạn mức hằng ngày rộng rãi (`480 min`), chuẩn bị đồng hồ bấm giờ độc lập.
- **Tạo phẩm:** `OGK-Agent.exe` (`AMD64`) đã cài đặt, các tệp thực thi kiểm thử vô hại (bao gồm một tệp có khoảng trắng/dấu ngoặc đơn trong tên tệp và một bản sao đổi tên để kiểm thử SHA-256).
- **Thao tác:**
  1. Bắt đầu đồng hồ bấm giờ thực: tương tác chủ động trên desktop khoảng 45 phút, để hoàn toàn nhàn rỗi 10 phút (phải ngừng tính giờ sau 5 phút nhàn rỗi) và khóa Windows trong 5 phút (phải tính `0 s`).
  2. Trong thời gian hoạt động, xác minh ứng dụng vô hại mới mở xuất hiện trong danh mục `+ Thêm ứng dụng` của phụ huynh mà không cần nhập mã băm thủ công; chặn ứng dụng đó (và kiểm thử tệp thực thi có khoảng trắng/dấu ngoặc đơn); xác minh bản sao đổi tên có cùng SHA-256 cũng bị chấm dứt và được gộp chung dưới một danh tính ứng dụng trong Báo cáo.
  3. So sánh `overall_seconds` và Top 10 ứng dụng người dùng (tách biệt với `Ứng dụng hệ thống & nền`) giữa Web Phụ huynh và Web Trẻ em.
- **Kết quả kỳ vọng:** Sai số thời gian hoạt động `<= ±30 s/hr`; khoảng nhàn rỗi >5 phút và khoảng khóa màn hình cộng `0 s`; chặn đổi tên theo SHA-256 thành công mà không gây bão thông báo `AccessDenied`; báo cáo Phụ huynh và Trẻ em khớp nhau.
- **Bằng chứng cần thu thập:** Nhật ký đồng hồ bấm giờ (mốc bắt đầu/nhàn rỗi/khóa/kết thúc), ảnh chụp màn hình báo cáo Phụ huynh & Trẻ em, ảnh chụp bộ chọn `app-inventory`, nhật ký `Block 2 AppBlock`.
- **Tiêu chí PASS / FAIL:** PASS nếu `|reported_active - stopwatch_active| <= 30 s`, tổng của Phụ huynh/Trẻ em khớp nhau, và chặn & gộp ứng dụng theo SHA-256 đều đạt; sai số `> 30 s` hoặc bão thông báo lỗi không tiết lưu là FAIL.
- **Khôi phục:** Gỡ các quy tắc chặn ứng dụng kiểm thử trong `/parent/` sau khi ghi nhận bằng chứng.

### M4 — Vận hành ngoại tuyến, Bền vững qua khởi động lại, Đổi chỉ số card mạng & Kết nối lại (`F-P1-16`, `F4.5`, `P5-P1-01`)
- **Điều kiện trước:** Thiết bị trẻ em #1 (`S2-enrolled`) đang trực tuyến với chính sách `vN` đang hiệu lực và đã ghi nhận `used_seconds > 0`.
- **Tạo phẩm:** `OGK-Agent.exe` (`AMD64`) đã cài đặt, `startup-diagnostics.log`, công cụ bật/tắt card mạng (vô hiệu hóa/bật lại NIC hoặc ngắt mạng LAN ảo).
- **Thao tác:**
  1. Ngắt kết nối mạng LAN trên Thiết bị trẻ em #1; xác nhận Khay hệ thống trẻ em chuyển trung thực sang trạng thái ngoại tuyến trong khi DNS lưu đệm (`REFUSED` với tên miền bị chặn, `NOERROR` với `tongdai111.vn`) cùng thực thi ứng dụng/thời gian vẫn tiếp tục.
  2. Khởi động lại Thiết bị trẻ em #1 **trong khi vẫn đang ngoại tuyến** (kể cả khi Windows thay đổi `InterfaceIndex` của card mạng); đăng nhập bằng `child-test` sau khi chờ 15–20 giây ở màn hình đăng nhập Windows.
  3. Xác minh `OGKAgentService` giữ trạng thái `Running` (không có lỗi sập `WTSQueryUserToken 1008` trước đăng nhập, không có lỗi sập ảnh chụp DNS do chỉ số cũ), hạn mức đã dùng không bị đặt lại, và tệp `dns-settings-journal.json` tồn tại trong `%ProgramData%\OGK-Agent`.
  4. Kết nối lại mạng LAN; quan sát tự động làm mới token (`401` -> `/auth/refresh`), heartbeat (`200 OK`), kết nối lại WSS, xả hàng đợi outbox không trùng lặp sự kiện, và Khay hệ thống trẻ em tự động trở lại Online mà không cần khởi động lại dịch vụ.
- **Kết quả kỳ vọng:** Khởi động lại khi ngoại tuyến thành công sạch sẽ không dừng dịch vụ; hạn mức được bảo toàn; khi kết nối lại hệ thống đối soát đồng hồ và tải lên các sự kiện xếp hàng đúng một lần.
- **Bằng chứng cần thu thập:** `used_seconds` trước/sau khởi động lại, so sánh chỉ số `Get-NetIPInterface`, `startup-diagnostics.log`, Windows Application Event Log (`0` lỗi OGK), dấu thời gian `last_seen` trên Bảng điều khiển phụ huynh.
- **Tiêu chí PASS / FAIL:** PASS nếu dịch vụ tự khởi động sạch khi ngoại tuyến, bảo toàn hạn mức, vượt qua thay đổi chỉ số card mạng và tự động kết nối lại; mọi lỗi sập lúc khởi động hoặc Khay hệ thống kẹt trạng thái ngoại tuyến trong khi Phụ huynh hiển thị Online đều là FAIL.
- **Khôi phục:** Kết nối lại NIC ảo; nếu DNS bị gián đoạn do lỗi kiểm thử bên ngoài, chạy `OGK-Agent.exe maintenance` hoặc `install-windows.ps1 -Mode Uninstall` để xác minh hoàn tác.

### M5 — Hạn mức dùng chung hai thiết bị, Vòng đời nâng cấp, Thu hồi/Ghép nối lại & Xóa hồ sơ (`F4.1`, `F3.4`, `F4.5`, `P5-P2-05`)
- **Điều kiện trước:** Máy phụ huynh chạy `OGK-Server.exe` (`AMD64`) + HAI Thiết bị trẻ em x64 gốc (#1 và #2) cùng đăng ký dưới một hồ sơ trẻ em tổng hợp (kèm một hồ sơ anh/chị/em riêng biệt).
- **Tạo phẩm:** `OGK-Agent-Setup-x64.exe`, `packaging/install-windows.ps1`, `packaging/update-windows.ps1`.
- **Thao tác:**
  1. **An toàn nâng cấp:** Trên Thiết bị trẻ em #1, chạy `install-windows.ps1 -Mode Update -UseVersionedRelease -SkipWizard` và xác minh `active-release.txt`, đích lối tắt Start Menu, giữ nguyên `unins000.exe` và bảo toàn 100% `%ProgramData%\OGK-Agent` (không cần ghép nối lại).
  2. **Hạn mức dùng chung trực tuyến đồng thời:** Sử dụng đồng thời Thiết bị #1 và Thiết bị #2 trong 3–5 phút; xác minh hạn mức dùng chung trừ khoảng `~2 device-seconds/second`.
  3. **Dùng vượt mức ngoại tuyến đồng thời & đối soát đúng một lần:** Ngắt mạng cả hai thiết bị, dùng cả hai khi ngoại tuyến, kết nối lại lần lượt; xác minh sự kiện được tải lên đúng một lần và khóa kịp thời nếu tổng sau đối soát đã hết hạn mức.
  4. **Thu hồi & ghép nối lại:** Thu hồi một thiết bị kiểm thử trong `/parent/`, xác minh thông tin xác thực cũ nhận `401` và ngừng đồng bộ, sau đó đăng ký lại qua `OGK-Agent.exe setup` (xác minh dịch vụ `OGKAgentService` hiện có được cập nhật sạch sẽ không gặp lỗi `ERROR_SERVICE_EXISTS 1073`).
  5. **Xóa dữ liệu trực tuyến + ngoại tuyến:** Đưa Thiết bị #2 về ngoại tuyến, kích hoạt **Xóa toàn bộ dữ liệu của con tôi** trong `/parent/`. Xác nhận máy chủ xóa ngay các bảng của trẻ (hồ sơ anh/chị/em còn nguyên), Thiết bị #1 xóa sạch ngay và xác nhận biên nhận, Thiết bị #2 hiển thị `pending wipe`. Kết nối lại Thiết bị #2; xác nhận bộ nhớ đệm cục bộ bị xóa sạch, biên nhận cập nhật `pending wipe` -> `applied` mà không cần khởi động lại dịch vụ, và các lần tải lên muộn trả về `401`.
- **Kết quả kỳ vọng:** Nâng cấp theo phiên bản bảo toàn toàn bộ trạng thái và trình gỡ cài đặt; hạn mức đồng thời tính `2x`; token đã thu hồi bị từ chối; xóa dữ liệu trực tuyến+ngoại tuyến hoàn tất sạch sẽ không hồi sinh dữ liệu.
- **Bằng chứng cần thu thập:** Kiểm tra `active-release.txt` & đích tệp `.lnk`, ảnh chụp màn hình hạn mức dùng chung phía Phụ huynh, ảnh chụp `v1_deletion_wipes` / giao diện `pending wipe` -> `applied`, nhật ký xác minh `401`.
- **Tiêu chí PASS / FAIL:** Chỉ PASS khi hạn mức dùng chung hai thiết bị đồng thời, nâng cấp an toàn khóa tệp, thu hồi/ghép nối lại và xóa trực tuyến+ngoại tuyến đều thành công với hồ sơ anh/chị/em nguyên vẹn; mất dữ liệu khi nâng cấp hoặc lỗi biên nhận xóa là FAIL.
- **Khôi phục:** Đưa cả hai máy ảo trẻ em về `S2-enrolled` hoặc `S0-clean` sau khi thu thập bằng chứng.

### M6 — Gỡ cài đặt sạch & Đảm bảo khôi phục DNS / DoH (`P5-P1-02`, `P5-P2-05`)
- **Điều kiện trước:** Ghi lại DNS IPv4/IPv6 ban đầu (cả trường hợp card mạng dùng DHCP lẫn trường hợp đặt DNS tĩnh thủ công như `8.8.8.8`/`1.1.1.1`) và trạng thái registry `DnsOverHttpsMode` của Chrome/Edge trước khi cài đặt Agent trên Thiết bị trẻ em #1 & #2.
- **Tạo phẩm:** Windows Installed Apps (`unins000.exe`), `packaging/CaiDat_MayCon.bat` (`Uninstall`), `OGK-Agent.exe maintenance`.
- **Thao tác:**
  1. **Gỡ cài đặt thông thường (DHCP & DNS tĩnh):** Gỡ cài đặt qua Windows Installed Apps (`unins000.exe`) trên Thiết bị #1 (mốc nền DHCP) và qua `CaiDat_MayCon.bat` / `maintenance` trên Thiết bị #2 (mốc nền DNS tĩnh).
  2. **Gỡ cài đặt khi dịch vụ đã dừng/sập:** Trên snapshot mới (`S2-enrolled`), ép dừng/tắt `OGKAgentService` để DNS vẫn đang trỏ về `127.0.0.1` rồi chạy trình gỡ cài đặt khi dịch vụ đang dừng; xác nhận cơ chế khôi phục đọc `dns-settings-journal.json` (và xác minh nhánh dự phòng loopback nếu thiếu journal) rồi khôi phục DNS gốc & chính sách DoH trình duyệt.
  3. **Kiểm tra sau gỡ cài đặt:** Xác minh `sc.exe query OGKAgentService` trả về `1060` (không tồn tại), không còn tiến trình `OGK-Agent` nào, `C:\Program Files\OGK-Agent` và `C:\ProgramData\OGK-Agent` đã được xóa (chỉ khi khôi phục DNS thành công), DNS card mạng khớp mốc nền DHCP/tĩnh trước cài đặt (KHÔNG BAO GIỜ là `127.0.0.1`/`::1`), `DnsOverHttpsMode` của Chrome/Edge khớp trạng thái trước cài đặt và truy cập HTTPS bên ngoài thành công.
  4. **Kiểm tra báo lỗi trung thực (máy ảo cô lập):** Mô phỏng tình huống khôi phục bị chỉ-đọc/bị chặn hoặc xác minh độ phủ kiểm thử tự động rằng trình gỡ cài đặt thoát với mã lỗi `2`, cảnh báo rõ ràng cho người dùng và giữ lại `dns-settings-journal.json` mà không báo thành công.
- **Kết quả kỳ vọng:** DNS IPv4/IPv6 gốc (DHCP so với tĩnh) và DoH của Chrome/Edge được khôi phục chính xác trong cả trường hợp gỡ khi dịch vụ đang chạy lẫn đã dừng; không bị kẹt DNS loopback; kết nối internet bình thường được xác minh ngay sau khi gỡ cài đặt.
- **Bằng chứng cần thu thập:** `Get-DnsClientServerAddress` (IPv4 & IPv6) trước khi cài và sau khi gỡ, trích xuất registry `HKLM:\SOFTWARE\Policies\{Google\Chrome,Microsoft\Edge}`, `sc.exe query OGKAgentService` (`1060`), `Invoke-WebRequest https://example.com` bên ngoài (`200 OK`), mã thoát trình gỡ cài đặt.
- **Tiêu chí PASS / FAIL:** PASS nếu DNS DHCP/tĩnh gốc của mọi card mạng và DoH trình duyệt khớp trạng thái trước cài đặt, không còn dịch vụ/tệp OGK nào và HTTPS bên ngoài hoạt động; để sót `127.0.0.1`/`::1` hoặc báo thành công khi khôi phục thất bại là FAIL ngay lập tức.
- **Khôi phục:** Nếu lỗi kiểm thử để lại DNS loopback trên máy ảo kiểm thử, chạy `Set-DnsClientServerAddress -InterfaceIndex <idx> -ResetServerAddresses` và gỡ bỏ `DnsOverHttpsMode` bị ép buộc, hoặc khôi phục máy ảo về `S0-clean`.

---

## 5. Hướng dẫn thu thập bằng chứng

Gom các tài liệu sau vào một tệp nén bằng chứng duy nhất (`ogk-amd64-acceptance-<date>.zip`) và ghi lại bản tóm tắt vào [docs/windows-acceptance.md](./windows-acceptance.md):

1. `dist\windows-bundle-sha256.csv` và `dist\OGK-Agent-Windows.zip.sha256`.
2. Toàn bộ thư mục `C:\OGK\evidence\amd64-block1\` (`summary.md`, `self-check.json`, `scm-status.txt`, `acl-program-files.txt`, `dns-corpus-report.json`, `pytest.log`, `node.log`).
3. Toàn bộ thư mục `C:\OGK\evidence\amd64-block2\` (`summary.md` + các tệp nhật ký từng giai đoạn).
4. Ảnh chụp màn hình/ghi chú cho **M1–M6** (số build hệ điều hành, phiên bản Chrome & Edge, số đo đồng hồ bấm giờ, biểu tượng khay hệ thống, `blocked.html`, đối soát hai thiết bị & xóa dữ liệu).
5. Chỉ sau khi **tất cả** các dòng `AMD64` bắt buộc đều đạt, mới cập nhật `F-P0-05` trong [docs/audit.md](./audit.md) và [docs/progress.md](./progress.md).

---

## 6. Quy trình dọn dẹp & Hoàn tác

Sau khi hoàn tất nghiệm thu (hoặc nếu hủy giữa chừng):

```powershell
# 1. Stop & remove Windows service (automatically restores adapter DNS and Chrome/Edge DoH policies)
Stop-Service OGKAgentService -ErrorAction SilentlyContinue
& 'C:\Program Files\OGK-Agent\OGK-Agent.exe' remove
# Verify DNS restored (must NOT be 127.0.0.1):
Get-DnsClientServerAddress -AddressFamily IPv4 | Where-Object { $_.ServerAddresses -contains '127.0.0.1' }

# 2. Remove installed binaries, ProgramData state, and temporary evidence
Remove-Item -Recurse -Force 'C:\Program Files\OGK-Agent', 'C:\ProgramData\OGK-Agent', 'C:\OGK\evidence' -ErrorAction SilentlyContinue

# 3. Remove isolated test account and disposable backend DB (on parent host)
net user child-test /delete
# If using a VM, revert cleanly to snapshot S0-clean.
```
