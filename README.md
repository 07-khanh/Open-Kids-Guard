# MMT Project

For the supported **Python 3.13 / Windows 10/11 x64 development baseline**, use
[Reproducible development setup](./docs/windows-development.md). It covers the
separate pip-tools runtime/dev locks, fresh environments, explicit database
seeding and test commands. The legacy usage instructions below are not the
Milestone 2 setup or Windows release acceptance evidence.

> **OGK-Agent service integration:** the current agent entry point uses the
> provisioned HTTPS service/tray architecture. See [agent/SERVICE.md](./agent/SERVICE.md)
> for setup, diagnostics, scope and Windows acceptance gates. The older interactive
> agent launcher/pairing instructions below describe the legacy application and
> do not install or launch the new service.

MMT giúp phụ huynh quản lý thời gian sử dụng máy tính của trẻ trên Windows và Linux. Mỗi hồ sơ trẻ ghép với một máy. Phụ huynh đặt giới hạn và duyệt yêu cầu trên dashboard web, còn Agent trên máy con áp dụng các quy tắc.

## Chức năng

| Thành phần | Chức năng |
| --- | --- |
| Dashboard phụ huynh | Tạo hồ sơ và mã ghép nối, đặt hạn mức ngày và giờ giới nghiêm, quản lý quy tắc web và ứng dụng, duyệt hoặc từ chối yêu cầu, xem báo cáo và cảnh báo. |
| Góc Của Con | Đăng nhập bằng PIN, xem thời gian còn lại, mở web và gửi yêu cầu khi gặp giới hạn, xin thêm giờ hoặc xin mở web và ứng dụng, xem phản hồi và lịch sử yêu cầu. |
| Agent máy con | Đồng bộ quy tắc, ghi nhận hoạt động ứng dụng, chặn ứng dụng theo quy tắc và khóa màn hình khi đến giờ giới nghiêm hoặc hết hạn mức ngày. Khi máy con đang kết nối, phụ huynh có thể khóa, mở khóa hoặc gửi lời nhắn tới máy đã chọn. |
| Tiện ích Chrome/Edge | Duyệt web tự do có lọc, đếm giờ tab đang sử dụng, chặn và cảnh báo tên miền 18+ trong danh sách lọc. |
| Backend | Lưu hồ sơ, yêu cầu và dữ liệu sử dụng trong SQLite, tách báo cáo theo thiết bị và đặt lại bộ đếm lúc 00:00 theo múi giờ áp dụng. Mặc định là giờ Việt Nam (UTC+7). |

## Chuẩn bị

Cài **Python 3.11 trở lên** và Git trên hai máy. Trên Windows, kiểm tra lệnh `python --version` chạy được trong terminal. Trên Linux, cần có `python3`, mô-đun `venv` và quyền `sudo` trên máy con. Khi dùng trong gia đình, hai máy cần kết nối cùng mạng LAN để Agent có thể truy cập Backend.

Lấy nhánh `main` trên cả hai máy.

```bash
git clone --branch main https://github.com/huynhyesen/MMT-Project.git
cd MMT-Project
```

## Cài đặt và sử dụng

### 1. Khởi động máy phụ huynh

Chạy launcher từ thư mục dự án.

| Hệ điều hành | Lệnh |
| --- | --- |
| Windows, Command Prompt | `KhoiDong_ChaMe.bat` |
| Linux | `bash KhoiDong_ChaMe.sh` |

Launcher tạo môi trường Python khi cần và hỏi mật khẩu nếu `MMT_PARENT_PASSWORD` chưa được đặt. Trên Windows, nhập mật khẩu ở cửa sổ **MMT Backend Server**.

Mở `http://localhost:8008/parent/` trên máy phụ huynh. Tên đăng nhập là **`parent`**. Dùng mật khẩu vừa nhập hoặc giá trị đã cấu hình trong `MMT_PARENT_PASSWORD`. Giữ Backend chạy trong lúc sử dụng app.

### 2. Tạo hồ sơ và ghép nối máy con

1. Trên dashboard phụ huynh, vào **Hồ sơ trẻ → Thêm hồ sơ bé**. Nhập tên trẻ, PIN 4 chữ số và hạn mức ngày. Bạn có thể đặt tên máy ngay trong biểu mẫu.
2. Sau khi lưu hồ sơ, dashboard hiện mã ghép nối dùng một lần, có hiệu lực **10 phút**.
3. Trên máy con, chạy `Chay_MayCon.bat` (Windows) hoặc `bash Chay_MayCon.sh` (Linux). Chấp nhận yêu cầu quyền quản trị rồi nhập mã ghép nối. Nếu Agent không tìm thấy Backend, nhập địa chỉ máy phụ huynh hiển thị trong launcher, ví dụ `http://192.168.1.10:8008`.
4. Sau khi ghép nối, giữ Agent chạy. Mở **Góc Của Con** từ Agent và nhập PIN của hồ sơ đã ghép.

Nếu mã hết hạn, mở thẻ hồ sơ và chọn **Mã ghép nối** để lấy mã mới. Để chuyển hồ sơ sang máy khác, chọn **Đổi máy**. Thao tác này thu hồi quyền truy cập của máy cũ. Nếu máy đích từng được ghép nối, chạy lại launcher với `--pair`. Trên Windows, chạy lệnh này từ Command Prompt đã mở bằng quyền quản trị.

```bat
Chay_MayCon.bat --pair
```

```bash
bash Chay_MayCon.sh --pair
```

### 3. Bật đếm giờ web và lọc 18+

Cài tiện ích trong hồ sơ Chrome hoặc Edge mà trẻ sử dụng trên máy con.

1. Mở `chrome://extensions` hoặc `edge://extensions`.
2. Bật **Chế độ dành cho nhà phát triển**, chọn **Tải tiện ích đã giải nén** (*Load unpacked*) và chọn thư mục `browser-extension` trong dự án.
3. Mở lại **Góc Của Con** từ Agent và đăng nhập PIN. Chờ dòng **Tiện ích MMT đang lọc web và đếm giờ trong hồ sơ trình duyệt này**. Sau khi khởi động lại trình duyệt, mở lại dashboard để kết nối phiên theo dõi.

Web thông thường và tên miền chưa phân loại được mở ngay. Trên dashboard phụ huynh, dùng **Quy tắc Web/App** để đặt riêng một tên miền:

| Quy tắc | Khi trẻ mở web |
| --- | --- |
| **Cho mở** | Mở được trong hạn mức đã lưu. Chọn **Không giới hạn** nếu không muốn giới hạn riêng trang đó. |
| **Cần xin phép** | Trang thông báo có nút **Xin phép**, điền sẵn tên miền vào yêu cầu. |
| **Chặn** | Tiện ích chặn tên miền và tên miền con theo quy tắc đã lưu. |
| **Hết giờ** | Tab đang sử dụng chuyển sang màn hình hết giờ và có nút **Xin thêm giờ**. |

Đồng hồ trong **Góc Của Con** hiển thị thời gian Backend đã ghi nhận và làm mới định kỳ. Agent chỉ đo ứng dụng đang ở tiền cảnh khi người dùng vừa thao tác. Chrome và Edge được đo theo tab bằng tiện ích. Trên Linux, việc ghi giờ ứng dụng cần phiên X11 với `xprop` và `xprintidle`; phiên Wayland vẫn có thể ghi giờ web bằng tiện ích.

Tiện ích đo thời gian khi tab được chọn và cửa sổ trình duyệt có tiêu điểm. Video đang phát có tiếng vẫn được tính trong tab hiển thị khi trẻ rời chuột và bàn phím. Báo cáo lưu tên miền và số giây. Ví dụ, `youtube.com` và `m.youtube.com` thuộc nhóm **Giải trí & Game**. Tên miền ngoài danh sách phân loại được xếp vào **Chưa phân loại**.

Tên miền 18+ thuộc bộ lọc bị chặn trước khi tải. Trang thông báo cho trẻ biết lý do và dashboard phụ huynh nhận cảnh báo có tên miền, hồ sơ và thời điểm. Các lần thử lại trên cùng tên miền trong vòng 5 phút được gộp. Tiện ích cần một phiên Góc Của Con đã đăng nhập để gửi cảnh báo. Bộ lọc áp dụng theo tên miền, nên nội dung 18+ bên trong một nền tảng thông thường có thể lọt qua.

Tiện ích chỉ lọc theo tên miền và gửi tín hiệu hoạt động để đếm giờ. Tiện ích không kiểm tra tiêu đề, mô tả, đề mục hay nội dung trang, kể cả video YouTube.

Máy phụ huynh có thể đặt `MMT_ADULT_DOMAINS_FILE` trỏ tới một file UTF-8 với mỗi tên miền trên một dòng. Backend đọc lại file định kỳ và gửi danh sách bổ sung cho tiện ích. Có thể cập nhật file từ một nguồn đã kiểm duyệt mà không gửi lịch sử duyệt web ra ngoài MMT. File hỗ trợ tối đa 10.000 tên miền và dung lượng tối đa khoảng 1 MiB.

Agent áp dụng quy tắc ứng dụng theo tên tiến trình, ví dụ `RobloxPlayerBeta.exe` hoặc `roblox`. Với quy tắc **Cho mở** có hạn mức riêng, Agent đóng ứng dụng khi chạm hạn mức đo được. Thời gian web trong Chrome/Edge tiếp tục được quản lý theo tên miền. Chế độ giám sát tiến trình chỉ chạy khi Agent được khởi động riêng với `--supervisor`. Các đường dẫn phân tích văn bản/hình ảnh đã được gỡ khỏi luồng chạy; API `/ai/content-check` không còn được cung cấp.

### 4. Đặt giờ giới nghiêm

Trong dashboard phụ huynh, mở **Giờ giới nghiêm**, nhập giờ bắt đầu và kết thúc rồi bấm lưu. **Múi giờ áp dụng** mặc định là Việt Nam (`Asia/Ho_Chi_Minh`, UTC+7). Nhập `00:55` cho 12 giờ 55 phút đêm. Khung `00:55–06:00` bắt đầu lúc 00:55 và kết thúc đúng lúc 06:00.

Giờ giới nghiêm, hạn mức và báo cáo trong ngày đều theo múi giờ áp dụng. Cấu hình cũ chưa có múi giờ tự động dùng giờ Việt Nam. Múi giờ đã lưu vẫn được giữ. Để chuyển một cấu hình cũ về giờ Việt Nam, chọn `Asia/Ho_Chi_Minh` rồi lưu.

Các lượt duyệt mở web/app và cộng giờ được cấp trong ngày hiện tại. Chúng hết hiệu lực lúc 00:00 theo múi giờ áp dụng. Hạn mức gốc do phụ huynh đặt được lưu riêng. Hạn mức và quy tắc đã lưu từ bản cũ vẫn được dùng làm cấu hình gốc.

## Cập nhật và khôi phục

- Khi cập nhật, tắt Backend và Agent rồi sao lưu `backend/app.db` trên máy phụ huynh. Trong thư mục dự án đang ở nhánh `main`, chạy `git pull --ff-only origin main` trên hai máy. Khởi động lại Backend và Agent, sau đó bấm **Tải lại** trên thẻ tiện ích Chrome/Edge.
- Nếu dùng bản clone mới và muốn giữ hồ sơ cũ, chép bản sao `backend/app.db` vào đúng đường dẫn ở bản clone mới trước lần chạy đầu tiên. Agent cũ chưa có thông tin xác thực của phiên bản này cần ghép lại qua **Hồ sơ trẻ → Đổi máy**.
- `GoChan_MayCon.bat` và `GoChan_MayCon.sh` dùng để khôi phục khi mục chặn MMT còn sót trong file `hosts` sau khi Agent đã tắt, chẳng hạn sau một lần tắt máy đột ngột. Agent tự dọn các mục này khi thoát bình thường. Việc chạy công cụ khôi phục chỉ tác động đến lớp chặn qua `hosts`.

## Phát triển và kiểm thử

Hợp đồng giao thức chuẩn của Milestone 1 nằm trong [shared/contracts](./shared/contracts/README.md): ownership/RBAC, chính sách ký Ed25519, sự kiện F3, heartbeat/lệnh và IPC cục bộ. Đây là hợp đồng cho các milestone tiếp theo; API cũ chưa chuyển sang toàn bộ giao thức mới.

Backend dùng FastAPI, Uvicorn, SQLAlchemy và SQLite. Hai dashboard dùng HTML, JavaScript, Tailwind CSS và Chart.js, với tài nguyên được phục vụ từ Backend. Agent dùng Python và WebSocket để đồng bộ, còn tiện ích trình duyệt nằm trong `browser-extension`.

Từ thư mục gốc, tạo môi trường ảo, cài phụ thuộc và chạy kiểm thử.

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install pip==25.2
.venv/bin/python -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -v
```

Trên Windows, dùng `py -3.13 -m venv .venv` và đường dẫn `.venv\Scripts\python.exe` theo [hướng dẫn thiết lập](./docs/windows-development.md).

Backend lab bắt buộc dùng HTTPS/TLS 1.2+, kể cả trên LAN. Tạo chứng chỉ cục bộ bằng `python -m backend.scripts.lab_tls --out lab-tls --host localhost --host 127.0.0.1 --host 192.168.1.10 --include-signing-keys` sau khi cung cấp khóa server qua môi trường. Chạy `python -m backend.serve --cert lab-tls/cert.pem --key lab-tls/key.pem` hoặc đặt `MMT_TLS_CERT`/`MMT_TLS_KEY` trước khi dùng launcher Windows. Xác minh CA, fingerprint và public key ngoài băng trước khi gửi thông tin ghép nối. Xem [quy trình PIN, chứng chỉ và luân phiên khóa](./docs/auth-and-trust.md).

Khi thêm lớp Tailwind vào dashboard, dùng Tailwind CSS 3.4.19 để tạo lại `backend/app/assets/dashboard.css` từ HTML và JavaScript của hai dashboard, `backend/app/main.py` và `backend/app/services/classification.py`.

Chạy kiểm thử của tiện ích với Node.js 20 trở lên bằng lệnh `node --test browser-extension/tests/worker.test.cjs browser-extension/tests/v1.test.cjs`.
