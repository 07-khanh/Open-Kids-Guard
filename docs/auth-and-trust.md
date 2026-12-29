# Cột mốc 5–6: Xác thực và thiết lập độ tin cậy trong môi trường lab

Sử dụng Python 3.13 và các gói phụ thuộc đã được khóa phiên bản trong [Phát triển trên Windows](windows-development.md).
Cấp phát riêng khóa mã hóa dữ liệu của máy chủ và khóa ký Ed25519 thông qua
biến môi trường. Không có lệnh chứng chỉ nào thực hiện đăng ký thiết bị, đặt lại cơ sở dữ liệu hay
thiết lập thông tin đăng nhập sản xuất. Các bản cài đặt hiện có sẽ nhận thêm các bảng PIN và
extension tách biệt thông qua bước tạo lược đồ (schema creation); không chuyển đổi bản ghi cũ.

## Mã PIN của con và quyền truy cập extension

1. Đăng ký thiết bị theo quy trình cài đặt do phụ huynh kiểm soát trong
   [cấp phát dịch vụ](../agent/SERVICE.md). Không dán access token hoặc refresh
   token của thiết bị vào trình duyệt, URL, trang web hay extension.
2. Mở `/parent/v1-auth.html` qua HTTPS, đăng nhập bằng tài khoản phụ huynh v1 và
   đặt mã PIN 6–12 chữ số cho UUID thiết bị đã đăng ký. API là
   `PUT /api/v1/devices/{device_id}/child-pin`, JSON `{"pin":"<digits>"}`,
   yêu cầu cookie phiên phụ huynh và `X-CSRF-Token`. Thiết bị thuộc hộ gia đình khác trả về
   404. Thao tác này tự động cấp phát định danh chỉ đọc (read-only principal) cho con nếu cần.
   Việc đặt lại mã PIN được ghi nhật ký kiểm toán mà không lưu mã PIN hay giá trị băm của nó vào nhật ký.
3. Mở `/child/v1.html`. Nhập UUID thiết bị và mã PIN tương ứng. UUID chỉ là mã chọn
   thiết bị công khai, không phải thông tin xác thực; đây là mã PIN theo từng thiết bị, không phải
   chứng thực phần cứng (hardware attestation). Mã PIN của thiết bị khác không có hiệu lực.
   `POST /api/v1/auth/child-login` (JSON `device_id`, `pin`) không chấp nhận tên đăng nhập,
   mật khẩu tài khoản, agent bearer token hay dấu vân tay trình duyệt. Mã PIN được băm bằng Argon2id.
   Nhập sai năm lần sẽ khóa mã PIN của thiết bị đó trong mười lăm phút; giới hạn theo IP dùng chung
   là hai mươi lần thử đăng nhập trong mười lăm phút. Cả hai giới hạn đều được duy trì sau khi
   khởi động lại. Việc phụ huynh đặt lại mã PIN là đường khôi phục cục bộ; không tồn tại mã PIN vạn năng.
4. Phiên của con gắn chặt với thiết bị, hết hạn tuyệt đối sau mười hai giờ,
   sử dụng cookie Secure/HttpOnly/SameSite=Lax và cơ chế CSRF đồng bộ (synchronizer CSRF).
   Đăng nhập từ chối các origin khác nguồn. Báo cáo và nhật ký kiểm toán chỉ sử dụng các bản ghi chuẩn thuộc quyền sở hữu của con.
5. Khi đã cài đặt extension, nhấn **Connect timing extension**. Trang web sẽ
   gọi `POST /api/v1/auth/extension-credential` kèm cookie phiên của con và CSRF token,
   sau đó chỉ truyền mã thông báo extension dạng mờ (opaque extension token) nhận được cho extension.
   Mỗi lần cấp mới sẽ thay thế extension token trước đó của thiết bị. Token hết hạn
   sau mười hai giờ kể từ lúc cấp, không có khả năng làm mới (refresh), và được lưu dạng băm trong
   SQLite. Token chỉ được lưu trong session storage của extension; không có bí mật nào của agent
   đi qua ranh giới trang web hoặc IPC. Cầu nối v1 chỉ chấp nhận trang HTTPS
   `/child/v1.html` tại đúng server origin của token.

Extension bearer token chỉ cấp quyền cho đúng các thao tác sau:

| Endpoint | Quyền hạn và dữ liệu được lưu trữ |
| --- | --- |
| `POST /api/v1/extension/pulse` | Quan sát `domain`/`browser` đang hoạt động theo phạm vi (hoặc tín hiệu duy trì rỗng); chỉ lưu một dấu thời gian tiếp nhận và chuyển tiếp tạm thời tên miền. Từ chối URL, văn bản, thời lượng và các khai báo danh tính. Chỉ việc quan sát của dịch vụ hệ thống mới đo thời gian sử dụng. |
| `GET /api/v1/extension/status` | Chỉ trả về ID thiết bị được gắn kết và phiên bản chính sách mới nhất. |
| `GET /api/v1/extension/policy` | Ảnh chụp chính sách điều hướng theo thiết bị (tương đương `DomainFilter`, không chứa thông tin xác thực của agent) phục vụ chặn trang đã lưu bộ nhớ đệm bằng MV3 bổ trợ ([extension-navigation-blocking.md](./extension-navigation-blocking.md)). |
| `GET /api/v1/extension/notices` | Tối đa hai mươi thông báo F3 gần nhất về ứng dụng/tên miền bị chặn của riêng thiết bị này. |

Token này không thể đọc báo cáo, xem thiết bị khác, đọc gói chính sách đã ký của agent hoặc trạng thái agent, gửi
hoạt động/thời lượng/khiếu nại, xác nhận hoặc phát lệnh, xoay vòng thông tin xác thực, đăng ký thiết bị
hay truy cập WebSockets. Cửa sổ popup của extension hiển thị trạng thái và các thông báo. Ở chế độ v1,
extension ghim HTTPS origin của hộ gia đình (`trustedOrigin` / tùy chọn `chrome.storage.managed.serverOrigin`)
và ngừng sử dụng các quy tắc chuyển hướng cũ cùng danh sách chặn nội dung người lớn tĩnh:
SYSTEM agent hiển thị công khai nắm quyền lọc DNS có thẩm quyền và các miễn trừ an toàn bất biến,
trong khi các quy tắc MV3 đóng vai trò bổ trợ cho điều hướng trang đã lưu bộ nhớ đệm. Chế độ này được duy trì
sau khi khởi động lại trình duyệt; cần kết nối lại khi extension token hết hạn hoặc sau khi khởi động lại trình duyệt.

Đăng xuất hoặc hết hạn phiên bảng điều khiển không thu hồi thông tin xác thực độc lập của extension hay
access/refresh token của thiết bị, không dừng SYSTEM agent và không đặt lại bộ đếm. Các tín hiệu pulse của extension
không tính vào tổng thời gian sử dụng; bộ quan sát phiên Windows đảm nhiệm bộ đếm này ngay cả khi không mở
bảng điều khiển hay extension. Đặt lại mã PIN, gỡ bỏ thiết bị và ghép nối lại sẽ thu hồi phiên của con
và thông tin xác thực của extension. Ghép nối lại sẽ xóa mã PIN cũ, yêu cầu phụ huynh cấp phát lại.
Riêng việc đặt lại mã PIN vẫn giữ nguyên thông tin xác thực và bộ đếm thời gian của agent.

Các trang xác thực tối giản này chưa triển khai biểu đồ báo cáo, trình chỉnh sửa chính sách
hay bảng điều khiển lệnh mở rộng thuộc Cột mốc 8 và 13.

## Khởi chạy TLS và thiết lập độ tin cậy ban đầu

Từ thư mục gốc của kho mã nguồn, khi đã cấp phát `MMT_DATA_KEY` và `MMT_SIGNING_KEY`
dưới dạng hai khóa 32-byte mã hóa base64 riêng biệt:

```sh
python -m backend.scripts.lab_tls --out lab-tls --host localhost --host 127.0.0.1 --host 192.168.1.10 --include-signing-keys
python -m backend.serve --cert lab-tls/cert.pem --key lab-tls/key.pem --port 8008
```

Thay địa chỉ IP ví dụ bằng địa chỉ LAN thực tế của máy chủ. Trường SANs phải bao phủ
mọi tên miền/địa chỉ IP mà máy khách sử dụng. Công cụ hỗ trợ sẽ tạo một thư mục mới, không bao giờ ghi đè
thư mục đã tồn tại, và ghi ra khóa riêng EC, chứng chỉ tự ký dùng cho lab và tệp công khai
`trust.json`. Tệp JSON này chứa dấu vân tay chứng chỉ SHA256, các `SPKI pin` SHA256
và, khi dùng tùy chọn trên, các khóa công khai Ed25519 thô theo từng ID. Công cụ chỉ in ra
dữ liệu công khai. Khóa TLS và khóa Ed25519 là hai loại khóa khác nhau cho các mục đích khác nhau.
Giữ khóa riêng TLS trên máy chủ, giới hạn quyền truy cập chỉ cho tài khoản dịch vụ/quản trị viên;
trên Windows cần thiết lập ACL thư mục hạn chế trước khi tạo khóa (chế độ quyền POSIX đơn thuần
không thiết lập ACL trên Windows).

`backend.serve` yêu cầu tham số chứng chỉ/khóa hoặc biến môi trường `MMT_TLS_CERT` và
`MMT_TLS_KEY`, kể cả khi khởi chạy qua trình chạy batch trên Windows. Thiếu hoặc sai cấu hình TLS
sẽ làm quá trình khởi chạy thất bại trước khi lắng nghe kết nối. Ngữ cảnh SSL của máy chủ Uvicorn
yêu cầu tường minh `TLS 1.2+` (TLS 1.2 trở lên). Đích khởi chạy gốc `backend.app.main:app` vẫn được giữ nguyên.
Khi cơ sở dữ liệu v1 đã được cấp phát sẵn (ví dụ qua `setup_server.py` hoặc
`backend.scripts.database seed`), `backend.serve` tự động bỏ qua lời nhắc
`MMT_PARENT_PASSWORD` cũ; các bản khởi chạy kiểu cũ chưa cấp phát vẫn yêu cầu mật khẩu này.
Cấp phát tài khoản v1 bằng `setup_server.py` hoặc các lệnh quản trị cơ sở dữ liệu tường minh.

Quản trị viên phải xác minh dấu vân tay chứng chỉ và khóa công khai dùng để ký
qua một kênh cục bộ/ngoài băng (out-of-band) đáng tin cậy trước khi sao chép dữ liệu công khai sang
agent hoặc gửi thông tin đăng ký. Sao chép chứng chỉ đã xác minh và tệp công khai
`trust.json` sang thiết bị chạy agent, sau đó chuẩn bị `%ProgramData%\OGK-Agent\service.json`
và tệp khởi tạo bằng lệnh `OGK-Agent.exe enroll --server https://<lan-ip>:8008/api/v1 --ca-file <cert.pem> --trust-bundle <trust.json> --dns-upstream <resolver-ip> --interface-index <idx>`
(hoặc `python -m agent.enroll ... --python-executable <venv-python>` khi chạy từ mã nguồn;
xem [cấp phát dịch vụ](../agent/SERVICE.md)). Agent yêu cầu đồng thời cả
xác thực CA/tên máy chủ lẫn khớp `SPKI pin` trước khi gửi bất kỳ byte xác thực HTTP hoặc WSS nào.
Chỉ khớp pin thôi không được phép bỏ qua xác thực CA. Trình duyệt cũng cần tin cậy chứng chỉ cục bộ
đã xác minh thông qua kho chứng chỉ của hệ điều hành/trình duyệt. Cơ chế khám phá (discovery)
chỉ cung cấp địa chỉ và không bao giờ tự cài đặt độ tin cậy.

## Chồng lấn vận hành và loại bỏ khóa cũ

Việc cập nhật độ tin cậy chạy cục bộ với quyền quản trị viên trong thư mục cấu hình được bảo vệ,
không thông qua IPC của con hay cơ chế khám phá. Thư mục và toàn bộ tệp CA/trust chỉ được phép ghi bởi
SYSTEM/Administrators. Dừng và khởi động lại agent quanh mỗi lần thay đổi cấu hình để các kết nối HTTP
trong pool và phiên WSS không thể giữ lại pin đã loại bỏ. Quá trình khởi động lại có kiểm soát này
tuân theo vòng đời dịch vụ hiển thị thông thường.

1. Tạo một hạt giống khóa ký (signing seed) mới ngoài hệ thống quản lý mã nguồn. Thiết lập `MMT_SIGNING_KEYS` thành
   đối tượng JSON ánh xạ `sign-v1` và `sign-v2` tới hạt giống base64 cũ và mới.
   Giữ `MMT_SIGNING_KEY_ID=sign-v1` trong giai đoạn chuẩn bị. Bản đồ khóa này thay thế hoàn toàn
   biến đơn `MMT_SIGNING_KEY`; ID đang hoạt động bắt buộc phải tồn tại trong bản đồ. Mỗi
   `key_id` của chính sách được yêu cầu phải nằm trong bản đồ này và hạt giống của nó phải khác
   khóa mã hóa dữ liệu. Thao tác phát hành có thể chỉ định tường minh bất kỳ ID nào đã cấu hình.
2. Tạo một thư mục TLS kế tiếp mới bằng công cụ hỗ trợ ở trên kèm tùy chọn
   `--include-signing-keys`, tạo ra gói công khai chứa cả hai khóa ký
   và TLS pin kế tiếp. Xác minh gói này cục bộ/ngoài băng. Không bao giờ sao chép
   hạt giống khóa ký hoặc khóa riêng TLS sang agent.
3. Đối với xoay vòng chứng chỉ tự ký, ghép nối hai chứng chỉ PEM công khai cũ và mới đã xác minh
   thành một tệp gói CA mới được bảo vệ (ví dụ trong Python:
   `Path('overlap-ca.pem').write_bytes(Path('old/cert.pem').read_bytes() + Path('next/cert.pem').read_bytes())`).
   Nếu một CA riêng ổn định ký cả hai chứng chỉ thì chỉ cần dùng gói CA hiện có của nó.
   Cập nhật độ tin cậy giai đoạn chồng lấn trên từng agent:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' trust --config "$env:ProgramData\OGK-Agent\service.json" --bundle next\trust.json --ca-file overlap-ca.pem
   # Source development environment:
   python -m agent.trust --config service.json --bundle next/trust.json --ca-file overlap-ca.pem
   ```

   Lệnh này xác thực và hợp nhất nguyên tử (atomically) các pin cùng key ID trong khi vẫn giữ nguyên
   danh tính, bộ đếm, thông tin xác thực và các cấu hình không liên quan. Một key ID không thể
   được gán lại cho dãy byte khác. Tệp trust sai định dạng hoặc rỗng sẽ giữ nguyên tệp cũ.
   Khởi động lại agent, kiểm tra trạng thái khởi động hiển thị và tín hiệu heartbeat thành công trước khi
   chuyển đổi máy chủ. Duy trì cả bộ khóa cũ và mới trong suốt quá trình triển khai.
4. Khởi động lại máy chủ với chứng chỉ/khóa kế tiếp và
   `MMT_SIGNING_KEY_ID=sign-v2`. Phát hành một chính sách **phiên bản cao hơn** với
   `key_id=sign-v2` cho mọi thiết bị, để mọi agent tải về và xác nhận
   heartbeat. Trong thời gian chồng lấn, agent chấp nhận cả hai TLS pin đã cấp phát và
   cả hai signing ID; các bước kiểm tra phiên bản, danh tính và thời hạn vẫn được áp dụng.
5. Sau khi mọi thiết bị đã lưu bộ nhớ đệm chính sách ký bằng khóa mới, chuẩn bị gói cuối cùng đã xác minh
   chỉ chứa pin mới và khóa công khai `sign-v2`. Dừng từng agent,
   loại bỏ độ tin cậy cũ và khởi động lại:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' trust --config "$env:ProgramData\OGK-Agent\service.json" --bundle final-trust.json --ca-file next\cert.pem --replace
   # Source development environment:
   python -m agent.trust --config service.json --bundle final-trust.json --ca-file next/cert.pem --replace
   ```

   Đồng thời xóa `sign-v1` khỏi bản đồ khóa trong biến môi trường của máy chủ. Các signing ID đã bị gỡ bỏ
   hoặc không xác định sẽ bị từ chối, bao gồm cả các chính sách đang lưu trong bộ nhớ đệm. Các TLS pin đã bị gỡ bỏ
   sẽ từ chối kết nối trước khi tiết lộ bearer token ngay cả khi CA vẫn
   tin cậy chứng chỉ cũ. Không loại bỏ một khóa ký khi vẫn còn agent ngoại tuyến
   cần chính sách được ký bởi khóa đó: hãy đưa thiết bị đó trực tuyến trong giai đoạn chồng lấn trước.
   Không đặt lại bộ nhớ đệm của thiết bị để né tránh việc bị từ chối.

Hệ thống không hỗ trợ thay thế độ tin cậy tự động qua mạng hay tự động quay lui âm thầm. Trước khi
loại bỏ khóa cũ, một đợt triển khai lỗi có thể khôi phục chứng chỉ máy chủ cũ trong khi
agent vẫn giữ cả hai pin. Chỉ phát hành phiên bản chính sách cao hơn; việc thay đổi khóa
không đặt lại ngưỡng phiên bản chính sách. Sau một sự cố lộ khóa, hãy chủ động xóa
mục tin cậy bị xâm phạm khỏi cấu hình do quản trị viên quản lý và
khởi động lại các dịch vụ liên quan; không duy trì trạng thái chồng lấn với khóa đã bị xâm phạm.

## Bằng chứng nghiệm thu và các bước kiểm tra còn lại trên Windows

Mốc kiểm thử lịch sử của Cột mốc 5–6 (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` hoàn tất với **275 passed** (26.99 giây);
hai bộ kiểm thử Node của extension hoàn tất với **8 passed**. Để xem mốc kiểm thử tự động hiện tại
qua các phiên bản đã kiểm tra, xem [docs/progress.md](./progress.md).

Bộ kiểm thử nghiệm thu Python bao phủ khóa mã PIN/IP bền vững, CSRF, quyền sở hữu,
phạm vi và thu hồi token, tăng bộ đếm độc lập với bảng điều khiển và gọi khóa màn hình gốc
(qua Windows adapter được chèn vào), giai đoạn chồng lấn/loại bỏ khóa, chống hạ phiên bản
chính sách đã ký, và kiểm tra HTTPS/WSS pin thực trước khi gửi bearer token. Các bắt tay TLS 1.1
bị từ chối bởi ngữ cảnh khởi chạy sản xuất. Bộ kiểm thử Node bao phủ
bước chuyển giao HTTPS v1, tín hiệu pulse rỗng ban đầu, hết hạn phiên và loại bỏ quy tắc cũ.
Cột mốc 10 bổ sung các pulse domain/browser tối giản và ghi nhận ứng dụng tiền cảnh; kết quả xác minh
hiện tại và quy trình khôi phục cục bộ của phụ huynh được ghi nhận tại
[vận hành ngoại tuyến và quản lý thời gian](./offline-and-timing.md).

Các hạng mục nghiệm thu trực tiếp trên máy ảo Windows vẫn còn chờ thực hiện gồm: bảo vệ `DPAPI`/ACL của `LocalSystem` (bao gồm
kế thừa ACL khi thay thế tệp cấu hình trust), tin cậy chứng chỉ trên Chrome/Edge,
luồng chuyển giao giữa trang PIN và extension, thông báo popup, đăng xuất/hết hạn phiên và tính liên tục của agent.
Các bài kiểm thử đa nền tảng không đồng nghĩa với việc đã nghiệm thu phát hành trên Windows.
