# Bảng điều khiển, báo cáo và bộ lọc tuyển chọn v1

## Khởi chạy và nâng cấp

Sử dụng trình khởi chạy HTTPS hiện có cùng các khóa/chứng chỉ được cấp phát cục bộ trong tài liệu
[xác thực và tin cậy](./auth-and-trust.md). Không có bất kỳ thông tin xác thực nào được nhúng trong
HTML. Phục vụ các bảng điều khiển trên **cùng origin** với API:

- `/parent/`: đăng nhập phụ huynh, chọn trẻ em/thiết bị thuộc quyền sở hữu, trình hướng dẫn ghép nối 2 bước bằng QR/mã số (`/api/v1/server/binding-info`), trình chỉnh sửa chính sách (bao gồm hạn mức dùng chung `AppGroup` trên máy tính), lệnh khẩn cấp, ngoại lệ lịch biểu có thời hạn, xét duyệt yêu cầu, báo cáo và xóa dữ liệu vòng đời.
- `/parent/v1-auth.html`: cấp phát/đặt lại mã PIN trẻ em gắn với thiết bị.
- `/child/`, `/child/index.html`, `/child/v1.html`: đăng nhập bằng mã PIN thiết bị, bàn giao tiện ích mở rộng giới hạn phạm vi, xem báo cáo của bản thân, gửi/xem yêu cầu phản hồi và lịch sử thay đổi quy tắc.
- `/kids/`: trang tải xuống thiết lập mạng LAN chỉ công khai (`OGK-Agent-Windows.zip`, `public-trust.zip`, dấu vân tay SHA-256 của chứng chỉ, hoàn toàn không chứa bí mật).

Các bảng điều khiển Tkinter trùng lặp đã được ngừng sử dụng kèm hướng dẫn đồng bộ để chuyển sang
các trang web này. Điều này không loại bỏ ứng dụng đồng hành dạng khay hệ thống/hộp thoại hiển thị
trực quan trên Windows. Các trang sử dụng module JavaScript thuần và các hàm trợ giúp API/báo cáo
dùng chung, không dùng CDN, phông chữ từ xa, framework frontend hay telemetry. Thiết kế này tuân
thủ quyết định #3; diễn giải về ví dụ framework của giảng viên vẫn được ghi nhận trong
[cơ sở hợp đồng](../shared/contracts/README.md) mà không tự nhận là đã được phê duyệt.

Đối với cơ sở dữ liệu v1 sạch hiện có, hãy dừng máy chủ và đảm bảo tường minh các bảng lược đồ
sạch còn thiếu (bao gồm `v1_request_states` và `v1_domain_attribution`) trước khi khởi động lại:

```sh
.venv/bin/python -m backend.scripts.database create-schema
```

Sử dụng môi trường dữ liệu/khóa ký được cấp phát bên ngoài như bình thường và trỏ tới
`MMT_DB_PATH`. Lệnh này chỉ chạy `create_all` mang tính bổ sung, giữ nguyên bản ghi hiện có và
không nạp dữ liệu mẫu, không đặt lại, không `ALTER` bảng hay thực hiện di trú dữ liệu cũ. Các dòng
yêu cầu cũ có mốc thời gian tạo chưa xác định và trạng thái chờ duyệt/đã phản hồi được suy diễn;
giao diện gắn nhãn các mốc thời gian thiếu là chưa ghi nhận. Không có cơ sở dữ liệu hiện hữu nào bị
thay đổi trong quá trình triển khai hay kiểm thử tính năng này. Cơ sở dữ liệu kiểm thử mới hoàn toàn
dùng một lần.

## Chính sách và lệnh điều khiển

Phụ huynh chọn một thiết bị thuộc quyền sở hữu và chỉnh sửa số phút ngày thường/cuối tuần, toàn bộ
336 khung giờ nửa tiếng trong tuần, các cặp tên/mã băm tệp thực thi đã đăng ký, hành động theo
tên miền/danh mục và giới hạn hằng ngày. Giới hạn theo từng quy tắc để trống có nghĩa là không giới
hạn cho quy tắc đó; điều này không bao giờ miễn trừ hạn mức tổng, lịch biểu hay khóa thủ công. Các
miễn trừ bất biến NT6 luôn đứng trước quy tắc chặn. Các tên miền trường học/cứu hộ thực tế của hộ
gia đình phải được cấu hình riêng; tên miền mặc định của Bộ Giáo dục không định danh trường học của
từng trẻ. Trình chỉnh sửa giữ nguyên các ràng buộc đã ký, múi giờ và cấu hình SafeSearch, tạo ID
chính sách mới cùng thời hạn hiệu lực chính xác bảy ngày và tăng phiên bản phát hành thêm một. Các
chỉnh sửa đồng thời từ bản cũ sẽ nhận HTTP 409 và bắt buộc tải lại. Key ID phải được cấu hình trên
máy chủ và được agent tin cậy.

Lệnh điều khiển sử dụng hàng đợi SQLite hiện có qua WSS đã xác thực và nhịp tim (heartbeat) 60 giây,
có thời hạn hiệu lực, thứ tự tuần tự và biên nhận bền vững. Bảng điều khiển thăm dò trạng thái liên
lạc thiết bị (`GET /api/v1/children/{child_id}/devices`), trạng thái chuyển phát và trạng thái xóa
chờ xử lý mỗi ba giây (cũng như khi quay lại tab hoặc nhấn làm mới thủ công) mà không làm mất các
chỉnh sửa chính sách chưa lưu; nhãn tùy chọn thiết bị hiện tại và trạng thái liên lạc của thiết bị
đang chọn được cập nhật tại chỗ trong khi giữ nguyên thiết bị đang chọn và các trường biên tập chưa
lưu, còn trạng thái lệnh hiển thị rõ pending/applied/expired/failed. Điều khiển khóa/mở khóa tác động
tới khóa thủ công; lệnh `+15 minutes` tác động một lần vào hạn mức dùng chung của trẻ cho đến nửa
đêm giờ hộ gia đình. Ngoại lệ lịch biểu yêu cầu thời hạn hết hiệu lực tường minh trong tương lai tối
đa bảy ngày và chỉ tạm bỏ qua lịch biểu của thiết bị được chọn. Các cơ chế chống phát lại lệnh, bảo
vệ qua khởi động lại và đảm bảo thứ tự của agent vẫn giữ nguyên hiệu lực. Chu kỳ phát hành/thăm dò
là mục tiêu giao thức; nghiệm thu độ trễ trên Windows thực vẫn đang chờ thực hiện.

Yêu cầu của trẻ không bao giờ bỏ qua quy tắc ngay lúc gửi. Phụ huynh có thể phản hồi, từ chối, phê
duyệt `+15 minutes`/mở khóa thủ công, hoặc phát hành quy tắc cho phép tường minh một tên miền/ứng
dụng đã đăng ký. Thao tác sau cùng yêu cầu chọn thiết bị và tên miền cụ thể; nó giữ nguyên danh mục
tuyển chọn của tên miền, và thay đổi chính sách tạo ra có đầy đủ bằng chứng kiểm toán cũ/mới. Phê
duyệt ứng dụng còn yêu cầu tên tệp thực thi và mã SHA-256 đã xác minh, thay thế các quy tắc xung đột
theo tên HOẶC mã băm trong khi giữ nguyên các quy tắc chặn không liên quan. Quy tắc này không bao
giờ miễn trừ hạn mức toàn cục, lịch biểu hay khóa thủ công. Quyết định yêu cầu cùng mọi lệnh/cấp
thêm/chính sách đi kèm được ghi nguyên tử trong cùng giao dịch SQLite hiện có. Lần phê duyệt thứ hai
hoặc đồng thời sẽ nhận HTTP 409 và không thể cấp thời gian hai lần. Lý do/phản hồi dạng văn bản tự
do vẫn được mã hóa AES-GCM; siêu dữ liệu quyết định có thể truy vấn tách biệt. Khiếu nại từ agent
hiện có và yêu cầu từ giao diện HTML trẻ em dùng chung một lịch sử. Mọi thao tác ghi đều yêu cầu
phiên phụ huynh/trẻ em hợp lệ và CSRF token đồng bộ, kèm kiểm tra vai trò/quyền sở hữu. Không có
bearer token hay refresh token của thiết bị nào đi vào bảng điều khiển.

## Hợp đồng báo cáo

`GET /api/v1/children/{child_id}/reports?days=7` mặc định lấy bảy ngày gần nhất theo giờ hộ gia đình
bao gồm cả hôm nay. `days` nằm trong khoảng 1–90; tham số tùy chọn `start=YYYY-MM-DD` chọn một
khoảng ngày giới hạn nằm trọn trong 90 ngày hộ gia đình gần nhất. Múi giờ được lấy từ hộ gia đình
thuộc quyền sở hữu, đồng bộ với múi giờ chính sách đang hiệu lực và `QuotaPeriodState` chỉ đọc
(không bao giờ lấy từ múi giờ phía client gửi lên), đảm bảo mức dùng `today_quota` và các lần cấp
`+15m` khớp với `heartbeat()` trên các múi giờ khác mặc định cũng như khi thay đổi múi giờ trong
tương lai. `daily` và `weekly` (tính từ thứ Hai) chứa tổng số giây overall/attributed/app/domain và
số lần chặn ứng dụng/tên miền tách biệt, kèm cờ boolean `has_telemetry` (cũng có ở cấp cao nhất và
trong `today_quota`) để bảng điều khiển phân biệt thiếu dữ liệu đo ("Chưa có dữ liệu") với xác nhận
không có hoạt động ("0 phút"). Báo cáo sử dụng ảnh chụp đọc `SQLite WAL` đã xác thực thay vì chiếm
khóa ghi của lệnh khẩn cấp; kiểm thử hồi quy ghi đồng thời xác minh việc chuyển phát lệnh vẫn sẵn
sàng khi đang mở báo cáo. `top_apps` và `top_domains` là hai bảng xếp hạng 10 mục độc lập, sắp xếp
theo thời lượng rồi theo tên. `category_seconds` tổng hợp các khoảng thời gian tên miền;
`blocked_attempts` đếm số sự kiện bị chặn chứ không tính thời gian.

Tổng số giây (`overall_seconds`) đến từ các bộ đếm tích lũy tách biệt theo từng thiết bị, được nối
theo ID ngày/chu kỳ tất định của trẻ. Việc sử dụng đồng thời nhiều thiết bị được tính thành nhiều
device-seconds. Các sự kiện `app_stop` và `domain_query` có thời lượng dương là các khoảng đã hoàn
tất, gắn dấu thời gian kết thúc; báo cáo cắt/tách chúng tại mốc nửa đêm giờ hộ gia đình, bao gồm cả
ranh giới DST. Các sự kiện DNS có thời lượng bằng 0 không cộng thêm thời lượng. Quy gán tên miền
trình duyệt thay thế cho quy gán tệp thực thi trình duyệt trên agent, nên quy gán ứng dụng và tên
miền không bao giờ bị cộng dồn vào bộ đếm tổng. ID chuyển phát ổn định giúp loại bỏ trùng lặp khi
tải lên. Các khoảng bị ngoại tuyến/chậm trễ/mất do áp lực bộ nhớ có thể khiến tổng thời gian quy gán
thấp hơn mức sử dụng tổng; báo cáo gần đây bằng 0 hoặc chưa đầy đủ không được trình bày như bằng
chứng không có hoạt động.

Dịch vụ tính toán danh mục dựa trên tên miền thực tế tạm thời và chính sách đã xác minh, sau đó đặt
danh mục cạnh sự kiện F3 đã tối giản trong một phong bì chuyển phát khép kín. Bảng riêng
`v1_domain_attribution` lưu siêu dữ liệu hẹp này. Nhờ vậy báo cáo giữ nguyên đúng danh mục như bộ
đếm hạn mức cục bộ ngay cả với chuyên mục thiếu nhi của một nhà xuất bản lớn hơn, mà không lưu tên
miền con đã duyệt. Xung đột thử lại không thể thay đổi quy gán đã chấp nhận. Các sự kiện lịch sử
không có trường danh mục tùy chọn sẽ dùng chính sách/bảng tham chiếu làm dự phòng; tên miền con chưa
được ghi không thể tái tạo lại. Bảy trường sự kiện F3 vẫn giữ nguyên chính xác. Giao diện gọi đây là
danh mục trang web thay vì suy diễn rằng đã kiểm tra nội dung trang.

Cả hai vai trò cùng đọc các endpoint báo cáo, yêu cầu và kiểm toán thuộc quyền sở hữu thông qua một
bộ hiển thị chung. Phiên trẻ em chỉ thấy hồ sơ của chính mình; phụ huynh chỉ thấy trẻ thuộc quyền sở
hữu; quản trị viên cài đặt không có quyền mặc nhiên truy cập dữ liệu hoạt động. Bản ghi kiểm toán
hiển thị ID/vai trò tác nhân, mốc thời gian UTC (hiển thị theo giờ địa phương), IP nguồn và ảnh chụp
cũ/mới. Quyết định yêu cầu, lệnh thủ công khẩn cấp, cấp thêm thời gian, ngoại lệ lịch biểu và thay
đổi chính sách đều được kiểm toán. Việc kết xuất sử dụng text node/`textContent`; tên/lý do/phản hồi
không tin cậy không thể chèn HTML. Các lịch sử đều được phân trang và giao diện tải toàn bộ các
trang thay vì âm thầm dừng ở 100 bản ghi.

## Bộ dữ liệu và đo thời gian

Xem [thư mục đóng gói sẵn](../agent/dns_data/README.md) để biết chi tiết về 421 mục, bí danh danh
mục, quy trình tuyển chọn theo mục đích, bảo trì và giới hạn an toàn. Các mục không phù hợp lứa tuổi
chỉ tồn tại dưới dạng mẫu tổng hợp thuộc miền dành riêng `.example`. Quá trình tái tạo mẫu kiểm thử
giữ nguyên thư mục dữ liệu thực. Không cần truy cập trang công cộng/nội dung người lớn hay dùng dịch
vụ phân loại/lịch sử của bên thứ ba cho kiểm thử.

Tiện ích mở rộng chỉ gửi quan sát tên miền/trình duyệt thông qua quyền năng giới hạn phạm vi của nó.
Bộ chuyển tiếp tạm thời tự hết hạn các quan sát và kiểm tra lại thông tin xác thực; dịch vụ xác minh
trạng thái tiền cảnh/đã mở khóa/không nhàn rỗi và đo thời gian trôi qua. Các bộ đếm tên miền/danh
mục lưu bền vững cấp dữ liệu cho hạn mức DNS và chính các khoảng F3 đã hoàn tất đó cấp dữ liệu cho
báo cáo. Khi tiện ích mở rộng bị thiếu/cũ, hệ thống quay về quy gán ứng dụng trong khi bộ đếm thời
gian tổng vẫn tiếp tục. Đăng xuất hoặc hết hạn bảng điều khiển không làm dừng việc đo thời gian.

## Bằng chứng nghiệm thu

Kiểm thử tự động bao phủ: cắt khoảng báo cáo và chọn múi giờ nửa đêm/DST, tách biệt top-10, bộ đếm
tổng độc lập, tính lũy đẳng khi thử lại tải lên, nhất quán giữa phụ huynh và trẻ em, cô lập quyền sở
hữu/quản trị viên, CSRF, tuần tự hóa trình chỉnh sửa chính sách, kết xuất DOM an toàn và phân trang,
tranh chấp khi phê duyệt yêu cầu, biên nhận/hết hạn lệnh, ảnh chụp đọc báo cáo WAL không chặn ghi,
phê duyệt ứng dụng đã đăng ký tường minh, quyết định mặc định cho tên miền thực, ưu tiên NT6 và bảo
toàn mẫu kiểm thử. Luồng xung pulse xác thực → chuyển tiếp → thời gian tiền cảnh → hạn mức lưu bền
vững → tải lên F3 → báo cáo đã được kiểm thử cho một nhà xuất bản thiếu nhi thực tế và một mẫu trung
tính. Kiểm thử DNS dùng trình phân giải giả lập cục bộ; tập mẫu tổng hợp an toàn tiếp tục đạt 50/50
bị chặn và 0/20 dương tính giả trên tên miền giáo dục.

Chỉ còn bước xác thực trình duyệt/mạng trên máy ảo Windows cho các Mốc 8, 12 và 13: tích hợp chứng
chỉ/PIN/tiện ích mở rộng trên Chrome/Edge; đo thời gian áp dụng chính sách trong vòng 60 giây và
chuyển phát lệnh khẩn cấp trong vòng 5 giây qua ngắt kết nối lại và xoay vòng token; thực thi thực
tế cổng 53/IPv4/IPv6, làm mới Secure DNS của trình duyệt, SafeSearch và khôi phục trình phân giải
khi gặp lỗi/sập/khởi động lại/gỡ cài đặt; giải thích chặn hiển thị rõ ràng; và sự nhất quán báo
cáo/kiểm toán giữa phụ huynh và trẻ em trong luồng trình duyệt thực tế. Các cổng dịch vụ, lưu trữ,
đóng gói, vòng đời và phát hành tổng thể của các mốc khác vẫn giữ hiệu lực riêng biệt. Bộ kiểm thử
tự động không thay thế cho tuyên bố nghiệm thu phát hành trên Windows.

### Vấn đề làm mới bảng điều khiển ghi nhận trên VM trực tiếp (2026-12-01)

- **Vấn đề quan sát được:** Sau khi khởi động lại `OGKAgentService` trên Windows ARM64 trong UTM,
  dịch vụ gửi heartbeat như kỳ vọng, nhưng `/parent/` cần tải lại toàn bộ trang mới hiển thị dấu
  thời gian `last contact` cập nhật của thiết bị vì `children/{child_id}/devices` chỉ được gọi trong
  `loadChild()` và bị bỏ sót ở cả `#refresh` lẫn vòng thăm dò trạng thái 3 giây.
- **Hướng xử lý:** Tách `parent-app/device-status.js` để làm mới tại chỗ dấu thời gian liên lạc của
  thiết bị ở cả làm mới thủ công (`#refresh`) lẫn vòng thăm dò 3 giây/hiển thị tab mà không gọi lại
  `loadPolicy()` khi thiết bị đang chọn không đổi, nhờ đó bảo toàn các chỉnh sửa chính sách chưa
  lưu. Việc xác minh lại trực tiếp trên trình duyệt sau khi khởi động lại dịch vụ vẫn nằm trong hạng
  mục xác thực trên VM Windows.

Mốc nền lịch sử cho Mốc 8, 12 và 13 (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` **314 passed**; Node.js 24.15.0:
`node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`
**13 passed** (`3` frontend, `10` extension); `pip check` sạch lỗi. Để xem mốc kiểm thử tự động hiện
hành qua các bản sửa đổi đã kiểm thử, tham khảo [docs/progress.md](./progress.md).
