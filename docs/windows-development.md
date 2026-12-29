# Thiết lập môi trường phát triển có thể tái lập

Sử dụng **CPython 3.13, 64-bit**, trên Windows 10/11 x64. Đây là phiên bản Python phụ
đã được kiểm thử; yêu cầu Python 3.11+ trong đặc tả chỉ là mức tối thiểu, không phải mục tiêu khóa phụ thuộc.
Cài đặt bản phân phối chính thức Python 3.13 Windows x64 kèm trình khởi chạy `py`
và hỗ trợ Tcl/Tk. Cài đặt Git và **Node.js 20+** (`node` có trong `PATH`),
bắt buộc để chạy đầy đủ bộ kiểm thử (bao gồm cả bộ kiểm thử Node cho browser-extension/frontend
và bài kiểm thử tương đương chính sách Python↔JavaScript của `pytest` trong
`backend/tests/test_pin_extension.py`). Chạy các lệnh bên dưới trong **PowerShell**,
từ thư mục gốc của kho mã nguồn. Quá trình phát triển và các bài kiểm thử logic/API thuần không yêu cầu
quyền quản trị viên.

## Tạo môi trường trống

```powershell
git clone https://github.com/07-khanh/Open-Kids-Guard.git MMT-Project
Set-Location MMT-Project
py -3.13 -c "import sys, struct; print(sys.version); assert struct.calcsize('P') == 8"
node --version
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==25.2
.\.venv\Scripts\python.exe -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m tkinter
```

Đóng cửa sổ kiểm thử Tk. Sử dụng đường dẫn đầy đủ đến trình thông dịch giúp tránh phải thay đổi
chính sách thực thi/kích hoạt của PowerShell. Để kiểm tra mốc cơ sở sạch, hãy dùng một thư mục chưa sử dụng
như `.venv\foundation-check` với `py -3.13 -m venv`, và thay đường dẫn trình thông dịch đó
trong các lệnh cài đặt và kiểm thử. Không tái sử dụng môi trường Python toàn cục
để xác lập kết quả cài đặt sạch.

| Bộ phụ thuộc | Mục đích |
| --- | --- |
| [backend.in](../requirements/backend.in) → [backend.txt](../requirements/backend.txt) | FastAPI, SQLAlchemy, Uvicorn, Passlib Argon2id/backend, cryptography, dữ liệu múi giờ và các gói phụ thuộc cần cho phần import dùng chung cũ |
| [windows-agent.in](../requirements/windows-agent.in) → [windows-agent.txt](../requirements/windows-agent.txt) | Quan sát tiến trình, DNS, PSL tích hợp sẵn, kênh truyền HTTPX/httpcore có ghim pin, WebSockets, cryptography, loopback API có xác thực và pywin32 chỉ dành cho Windows |
| [dev.in](../requirements/dev.in) → [dev.txt](../requirements/dev.txt) | pytest, pytest-asyncio, pip-tools và công cụ biên dịch/đóng gói cài đặt |

Chỉ cài đặt bộ runtime tương ứng trên máy chỉ chạy backend hoặc chỉ chạy agent.
Bộ dev bổ sung công cụ kiểm thử/đóng gói; cài đặt nó cùng cả hai bộ runtime khi chạy toàn bộ
bộ kiểm thử. Đầu vào của agent ràng buộc các phiên bản dùng chung theo khóa của backend;
ràng buộc không tự cài đặt các gói chỉ thuộc backend. Tệp gốc
[requirements.txt](../requirements.txt) bao gồm cả hai tệp khóa runtime, còn tệp cũ
[backend/requirements.txt](../backend/requirements.txt) chỉ bao gồm runtime của backend.
Cả hai điểm vào tương thích này đều không còn cài đặt công cụ kiểm thử.

## Cấp phát cơ sở dữ liệu phát triển tách biệt

Thực hiện bước này **trước khi import hoặc khởi chạy ứng dụng**, sử dụng một đường dẫn SQLite
chưa tồn tại. Mô-đun [quản trị cơ sở dữ liệu](../backend/scripts/database.py) hiện có
tạo lược đồ sạch một cách tường minh và khởi tạo dữ liệu mẫu ổn định gồm hộ gia đình, phụ huynh, con,
và hai ID thiết bị chưa ghép nối. Lệnh sẽ từ chối nếu cơ sở dữ liệu đã tồn tại trừ khi có yêu cầu
đặt lại tường minh. Lệnh không di chuyển dữ liệu cũ.

```powershell
New-Item -ItemType Directory -Force .venv\local-data | Out-Null
$env:MMT_DB_PATH = Join-Path (Get-Location) '.venv\local-data\development.db'
$env:MMT_DATA_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
$env:MMT_SIGNING_KEY = .\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
.\.venv\Scripts\python.exe -m backend.scripts.database seed
```

Nhập mật khẩu duy nhất dài tối thiểu mười ký tự tại lời nhắc ẩn.
Tên đăng nhập của tài khoản phụ huynh mẫu là `parent`. Không có token thiết bị hay thông tin xác thực sản xuất nào
được tạo sẵn. Lưu hai khóa riêng biệt một cách an toàn bên ngoài thư mục mã nguồn và khôi phục
đúng các giá trị đó trong các phiên shell sau trước khi mở lại cơ sở dữ liệu này; tạo lại
khóa dữ liệu sẽ khiến các trường đã mã hóa hiện có không đọc được nữa. `MMT_DATA_KEY_ID` mặc định
là `data-v1`. Không commit khóa, mật khẩu hoặc tệp cơ sở dữ liệu. Quy trình cấp phát khóa sản xuất
tách biệt với ví dụ phát triển này.

Nếu đường dẫn đã tồn tại, hãy chọn một đường dẫn cơ sở dữ liệu mới chưa sử dụng. Chỉ khi cố ý
đặt lại bản demo dùng một lần, hãy dừng backend, kiểm tra kỹ `MMT_DB_PATH`, sau đó chạy
`python -m backend.scripts.database seed --reset --confirm-reset` bằng trình thông dịch venv.
Thao tác này xóa toàn bộ bản ghi của cơ sở dữ liệu đó; không bao giờ dùng nó như bước khởi động.
Khôi phục mật khẩu cục bộ sử dụng `python -m backend.scripts.database reset-password parent`
với cùng cơ sở dữ liệu và các khóa, đồng thời thu hồi toàn bộ phiên hiện có.

## Chạy mốc kiểm thử cơ sở

```powershell
.\.venv\Scripts\python.exe -m pytest -v
node --test browser-extension/tests/*.test.cjs frontend-tests/*.test.cjs
```

Chạy từ thư mục gốc để [pytest.ini](../pytest.ini) cấu hình các đường dẫn import. Các bài kiểm thử
tạo cơ sở dữ liệu tạm thời cô lập và không yêu cầu khởi tạo cơ sở dữ liệu thật,
cài đặt dịch vụ Windows hay thay đổi cấu hình DNS/tường lửa. Các bài kiểm thử quản trị khởi tạo mẫu
kiểm tra việc tạo sạch, bản ghi xác định, từ chối/xác nhận đặt lại tường minh và khôi phục mật khẩu trên cơ sở dữ liệu dùng một lần.

Đối với kiểm tra mốc cơ sở trên macOS/Linux với Python 3.13:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install pip==25.2
.venv/bin/python -m pip install -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt
.venv/bin/python -m pip check
.venv/bin/python -m pytest -v
```

`pywin32` được bỏ qua ngoài Windows. Các bài kiểm thử này không xác lập nghiệm thu cho dịch vụ Windows gốc,
`DPAPI`/ACL, hiển thị khay hệ thống, thời gian thực thi hay trình duyệt.
Xem [thiết lập dịch vụ và các cổng nghiệm thu](../agent/SERVICE.md). Cấp phát TLS
vẫn là một cổng phát hành riêng; trình khởi chạy HTTP thường kiểu cũ không phải là công thức triển khai an toàn.
Cột mốc 2 giữ lại các trình khởi chạy từ mã nguồn; **gói thư mục** PyInstaller biên dịch trên Windows
và xác thực cài đặt/gỡ cài đặt nằm ở Cột mốc 14.

## Cài đặt máy con Windows có hướng dẫn và thiết lập hộ gia đình

Đối với phụ huynh thiết lập máy tính Windows 10/11 x64 của con sau khi biên dịch hoặc
giải nén `dist\OGK-Agent\OGK-Agent.exe`, nhấp đúp vào
[CaiDat_MayCon.bat](../packaging/CaiDat_MayCon.bat) (thuần ASCII):

1. Yêu cầu nâng quyền Quản trị viên Windows (UAC) chuẩn một lần duy nhất qua
   `Start-Process -Verb RunAs` — không có thông tin xác thực, khóa riêng hay mật khẩu mặc định nào
   được nhúng trong trình khởi chạy.
2. Kiểm tra điều kiện tiên quyết và hiển thị menu tương tác gồm:
   - Cài đặt lần đầu (`packaging\install-windows.ps1 -Mode Install`) +
     `OGK-Agent.exe setup` có hướng dẫn (URL HTTPS máy chủ, xác minh dấu vân tay TLS SHA-256
     ngoài băng, và mã ghép nối có hiệu lực 10 phút).
   - Cập nhật tại chỗ an toàn (`packaging\install-windows.ps1 -Mode Update`,
     giữ nguyên `C:\ProgramData\OGK-Agent`).
   - Kiểm tra trạng thái dịch vụ và chẩn đoán khởi động.
   - Gỡ cài đặt sạch (`OGK-Agent.exe stop`, `remove`, khôi phục DNS/DoH).
3. Trên bảng điều khiển phụ huynh (`/parent/`), sau khi đặt mã PIN thiết bị trong mục
   **Device PIN settings**, nhấn **Sao chép liên kết đăng nhập cho con** để sao chép
   `/child/?device_id=<UUID>`. Khi mở liên kết đó trên trình duyệt máy con, hệ thống tự điền sẵn
   Device ID và xóa chuỗi truy vấn khỏi thanh địa chỉ để con chỉ cần
   nhập mã PIN 6–12 chữ số (giữ nguyên xác thực PIN gắn thiết bị
   và không dùng `localStorage`).

## Làm mới tệp khóa phụ thuộc có chủ đích

Sau khi chỉnh sửa các yêu cầu trực tiếp, dùng bộ công cụ dev đã cài và Python 3.13:

```powershell
.\.venv\Scripts\python.exe requirements/compile.py
```

[compile.py](../requirements/compile.py) gọi pip-tools theo thứ tự backend → agent → dev.
Công cụ giữ lại các phiên bản đã ghim hiện có bất cứ khi nào có thể. Để chủ động nâng cấp, chạy
`python -m piptools compile --upgrade --allow-unsafe --strip-extras --no-emit-index-url --no-emit-trusted-host --output-file requirements/backend.txt requirements/backend.in`
rồi lặp lại cho agent và dev, sau đó chạy lại công cụ hỗ trợ. Xem xét toàn bộ các phiên bản đã thay đổi,
chạy cài đặt sạch, `pip check` và toàn bộ bộ kiểm thử cơ sở trước khi commit.
Không dùng `pip freeze` làm nguồn phụ thuộc.

Các tệp khóa được biên dịch trên CPython 3.13/macOS. Công cụ hỗ trợ bảo toàn các yêu cầu trực tiếp có marker không hoạt động
đã ghim đầy đủ (hiện tại là pywin32 không có phụ thuộc kèm theo), vì
pip-tools thường bỏ qua chúng trên macOS/Linux. Các phụ thuộc bắc cầu đặc thù Windows
là greenlet/colorama được khai báo tường minh làm đầu vào. Hãy biên dịch lại trên Windows khi
thay đổi đồ thị phụ thuộc theo nền tảng và kiểm tra kỹ bản diff tạo ra.
Lệnh kiểm tra tính sẵn có của wheel Windows được dùng cho mốc cơ sở này là:

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp --abi cp313 --dest .venv\windows-wheels -r requirements/backend.txt -r requirements/windows-agent.txt -r requirements/dev.txt pywin32==311
```

Việc ghim tường minh pywin32 cũng giúp kiểm tra wheel của gói này khi chạy lệnh trên
máy không phải Windows, nơi đánh giá marker thông thường sẽ bỏ qua nó. Kiểm tra wheel
không thay thế cho một lần cài đặt và chạy kiểm thử gốc trên Windows.

## Mốc cơ sở nền tảng lịch sử đã ghi nhận (2026-11-30)

Máy chủ kiểm thử: macOS arm64, CPython **3.13.7** (kiểm tra môi trường sạch của Cột mốc 2).
Đã cài đặt cả ba bộ phụ thuộc đã biên dịch vào môi trường hiện có và cài độc lập
vào một môi trường trống `.venv/foundation-check` tạo bằng `python -m venv`
(không dùng system site packages). Để xem các mốc kiểm thử tự động hiện tại qua các phiên bản sau,
xem [docs/progress.md](./progress.md).

| Hạng mục xác minh | Kết quả |
| --- | --- |
| `.venv/bin/python -m pytest -v` | 228 passed trong 18.61 giây |
| `.venv/foundation-check/bin/python -m pytest -v` | 228 passed trong 23.23 giây |
| `python -m pip check` trong cả hai môi trường | Không có yêu cầu nào bị lỗi |
| `node --test browser-extension/tests/worker.test.cjs` | 6 passed |
| Lệnh tải binary wheel Windows x64 CPython 3.13 ở trên | Tất cả các gói đã khóa cùng pywin32 311 đều sẵn có |

Cả hai lần chạy Python đều ghi nhận 40 cảnh báo lỗi thời của phụ thuộc/mã cũ, cùng cảnh báo
chưa thiết lập fixture-loop-scope của pytest-asyncio; không có bài kiểm thử nào thất bại hoặc bị bỏ qua.
Các bài kiểm thử quản trị cơ sở dữ liệu hiện có chạy trên đường dẫn dùng một lần; không có cơ sở dữ liệu hiện hữu nào
bị đặt lại. Việc thực thi gốc trên Windows và nghiệm thu phát hành chưa được xác minh bởi
lần chạy trên macOS này.
