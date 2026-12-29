# Vận hành ngoại tuyến và thực thi giới hạn thời gian

Đây là đặc tả vận hành cho Cột mốc 9–10. Tài liệu này bổ sung cho
[các giao ước truyền thông](../shared/contracts/README.md) và [cấp phát độ tin cậy](./auth-and-trust.md).
Các thay đổi này không kéo theo việc đặt lại cơ sở dữ liệu, thay thế thông tin xác thực sản xuất hay
nghiệm thu phát hành trên Windows.

## Giới hạn hàng đợi và khoảng trống thu thập dữ liệu

Hộp thư đi (outbox) SQLite được bảo vệ cho phép tối đa **100 MiB dung lượng hàng đợi tính phí**.
Mỗi bản ghi được tính phí theo kích thước tải trọng đã niêm phong, độ dài định danh/loại bản ghi, và 512 byte cho
chỉ mục, siêu dữ liệu tuổi bản ghi và chi phí trang dữ liệu. Mức phí này được duy trì theo giao dịch
bằng các trigger SQLite, kể cả sau khi khởi động lại hoặc xóa bản ghi. Cơ chế WAL checkpointing và
mục tiêu kích thước nhật ký 4 MiB giới hạn sự phình to thường nhật của journal; phần cấp phát hệ thống tệp,
các trang trống SQLite, trạng thái bộ đếm và nhật ký lệnh nằm tách biệt khỏi
ngân sách tiếp nhận hàng đợi. Điều này không cam kết toàn bộ bản cài đặt chỉ chiếm tối đa 100 MiB.

Hoạt động thông thường bị giới hạn ở 90% ngân sách. Các bản ghi bảo mật, khiếu nại, chặn/khóa
và cảnh báo hạn mức được sử dụng 10% cuối cùng. Các bản ghi đã vào hàng đợi
không bao giờ bị đẩy ra để nhường chỗ cho lưu lượng mới hơn. Khi bão hòa hoàn toàn, bản ghi mới bị
từ chối, và các bộ đếm khoảng trống thu thập (collection-gap counters) bền vững sẽ ghi nhận loại bản ghi
cùng mọi loại sự kiện trọng yếu. Trạng thái hạn mức, đối soát thời lượng sử dụng và biên nhận lệnh vẫn có thể ghi
nằm ngoài hạn mức tiếp nhận thu thập hàng loạt. Một khiếu nại bị từ chối sẽ trả về HTTP 503 để giao diện
không báo nhầm là đã xếp hàng đợi. Hãy kết nối lại và thử gửi lại yêu cầu.

Tải trọng thô của hoạt động, khiếu nại và hàng đợi bảo mật hết hạn sau **30 ngày trôi qua đáng tin cậy**.
Hết hạn là một thao tác xóa lưu giữ tường minh: các bộ đếm khoảng trống tích lũy có giới hạn
vẫn bảo toàn số lượng theo loại/lý do và loại sự kiện trọng yếu; các đối tượng gốc, văn bản tự do
và trường chẩn đoán sẽ bị xóa. Nhờ đó, bằng chứng về sự cố trọng yếu vẫn tồn tại
vượt qua thời hạn lưu giữ thô và áp lực dung lượng. Các bộ đếm này tồn tại sau khi khởi động lại, được tải lên
theo cơ chế lũy đẳng bằng giá trị cực đại tích lũy, và có thể được phụ huynh sở hữu cùng con đọc
tại `GET /api/v1/children/{child_id}/collection-health`. Chúng tồn tại cho đến khi
xóa sạch bản cài đặt; không có tên miền hay văn bản tự do nào đi vào các bộ đếm này. Các bản ghi bảo mật thô
tách biệt khỏi hoạt động F3 và sử dụng lược đồ định kiểu riêng cùng ID sự kiện ổn định.

Ứng dụng đồng hành hiển thị lời giải thích đã xác nhận về trạng thái thu thập suy giảm khi số đếm khoảng trống
thay đổi, với tần suất thông báo lặp lại giới hạn tối đa một lần mỗi phút. Không thể hiển thị thông báo này
sẽ tuân theo quy tắc dừng vận hành hiển thị hiện có. Việc thu thập có thể tiếp tục ngay khi có lại dung lượng,
trong khi các khoảng trống trước đó vẫn hiển thị. Cửa sổ 30 ngày và giới hạn dung lượng là hai cận trên độc lập;
các đợt mất kết nối có lưu lượng cao có thể chạm giới hạn dung lượng sớm hơn.

Cơ chế lưu giữ sử dụng mốc cao nhất của thời gian đáng tin cậy (trusted-time high-water mark) được lưu bền vững
từ đồng hồ tương đối kể từ lúc khởi động, bao gồm cả thời gian ngủ (sleep). Việc tua ngược đồng hồ hệ thống
không thể gia hạn bản ghi. Một lần khởi động lại không chắc chắn sẽ tạm dừng các hạn chế của phụ huynh và
việc đặt lại ngày cho đến khi đối soát với máy chủ hoặc phụ huynh thực hiện khôi phục tường minh.
Các bản ghi có tuổi không xác định trong bộ nhớ đệm cũ sẽ bắt đầu tính từ thời điểm bảo trì đáng tin cậy đầu tiên;
tải trọng và bộ đếm hiện có được bảo toàn. Biên nhận lệnh là trạng thái giao thức, không phải hoạt động hết hạn:
chúng tồn tại cho đến khi máy chủ xác nhận đã nhận (và có thể được gửi lại an toàn).

Đo đạc trên CPython 3.13.7/macOS, ngày 2026-11-30: 1.000 khoảng thời gian tên miền F3 đại diện
sử dụng **308.000 byte đã niêm phong / 864.000 byte tính phí**. Ở tốc độ xấu nhất
không gộp là một khoảng thời gian mỗi giây, mức dung lượng thông thường 90% chứa được 109.226
khoảng như vậy (khoảng 30,3 giờ). Khi bật cơ chế gộp 60 giây cho ứng dụng tiền cảnh và
`domain_query` DNS (`agent/enforcement_worker.py`,
`agent/dns_proxy.py`), dung lượng ngoại tuyến 30 ngày thông thường thấp hơn rất nhiều so với ngưỡng 100 MiB
(`< 10 MiB` theo ước tính kiểm thử hồi quy), trong khi các bài kiểm thử bão hòa theo tỷ lệ vẫn
xác minh phần dự trữ trọng yếu 10%, tính toán dung lượng chính xác, ranh giới hết hạn, khởi động lại,
bằng chứng khoảng trống và trạng thái hạn mức không bị ảnh hưởng. Các quan sát thực tế về lưu trữ/thời gian trên Windows
thuộc đợt chạy nghiệm thu `AMD64` gốc đang chờ thực hiện (`F-P0-05`).

## Khôi phục cục bộ của phụ huynh

Khôi phục là thao tác quản trị viên Windows có nâng quyền do phụ huynh kiểm soát; không có
mật khẩu vạn năng, đường vòng IPC của con hay quyền chỉnh đồng hồ từ
extension. Lệnh chuẩn bị không thể giải mã bộ nhớ đệm `DPAPI` của `LocalSystem`. `LocalSystem` sẽ tiếp nhận
yêu cầu vào lần khởi động dịch vụ tiếp theo từ thư mục cài đặt hiện có chỉ dành cho SYSTEM/Administrators.

1. Đăng nhập bằng tài khoản quản trị viên Windows cục bộ của phụ huynh và mở
   PowerShell với quyền quản trị (elevated) tại thư mục dự án. Dừng dịch vụ:
   `Stop-Service OGKAgentService`. Lệnh sẽ từ chối chuẩn bị khôi phục khi dịch vụ
   đang chạy. Giữ nguyên thư mục được bảo vệ và khóa bộ nhớ đệm hiện có.
2. Xác minh thời gian UTC hiện tại bằng máy chủ gia đình đáng tin cậy hoặc một đồng hồ ngoài băng
   do phụ huynh kiểm soát. Không mặc nhiên tin vào đồng hồ Windows trên máy của con.
3. Chỉ đối với trường hợp khởi động lại/đặt lại không rõ ràng, chuẩn bị thời điểm đã xác minh:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' recover --trusted-time "2026-11-30T10:00:00Z"
   # Source development environment:
   .\.venv\Scripts\python.exe -m agent.local_recovery --trusted-time "2026-11-30T10:00:00Z"
   ```

   Thay dấu thời gian ví dụ bằng thời điểm thực tế vừa xác minh ngay
   trước khi chạy. Thời điểm này không được sớm hơn mốc neo bộ đếm đáng tin cậy gần nhất.
4. Để tiếp tục thực thi hạn chế sau khi chính sách hết hạn bảy ngày, trước tiên cần lấy một
   gói chính sách đã ký mới từ thao tác HTTPS đã xác thực phụ huynh
   `PUT /api/v1/devices/{device_id}/policy` (yêu cầu CSRF). Giữ nguyên
   ràng buộc thiết bị, dùng phiên bản chính sách kế tiếp, thời điểm phát hành hiện tại và thời hạn đúng bảy ngày.
   Chỉ sao chép gói chính sách trả về vào một tệp do phụ huynh kiểm soát, sau đó chạy:

   ```powershell
   # Frozen Windows bundle:
   & 'C:\Program Files\OGK-Agent\OGK-Agent.exe' recover --trusted-time "2026-11-30T10:00:00Z" --policy "C:\Parent\fresh-policy.json"
   # Source development environment:
   .\.venv\Scripts\python.exe -m agent.local_recovery --trusted-time "2026-11-30T10:00:00Z" --policy "C:\Parent\fresh-policy.json"
   ```

   Việc ký phải được thực hiện trên máy chủ; không bao giờ sao chép khóa riêng ký hoặc
   refresh token của agent sang trình duyệt/ứng dụng đồng hành. Nếu không có chính sách hợp lệ mới, quá trình khôi phục
   chỉ khôi phục thời gian đáng tin cậy còn **các hạn chế đã hết hạn vẫn tiếp tục tạm dừng**.
5. Chạy `Start-Service OGKAgentService`. `LocalSystem` xác minh chữ ký, ràng buộc thiết bị/chủ sở hữu,
   key ID và phiên bản trước khi thay đổi trạng thái, tiếp nhận yêu cầu, ghi nhận
   một sự kiện bảo mật và hiển thị lời giải thích khôi phục qua khay hệ thống hiển thị.
   Mức tiêu thụ, lịch sử sử dụng, hộp thư đi, thứ tự lệnh và cơ chế chống phát lại
   đều được giữ nguyên. Quá trình khôi phục mang mức tiêu thụ sang ngày mốc cao nhất hiện tại; không bao giờ
   cấp mới hạn mức. Các lượt cộng thêm thời gian trong ngày hiện có vẫn gắn với chu kỳ gốc của chúng.
6. Xác nhận biểu tượng khay hệ thống chính chủ, thông báo khôi phục và thời gian còn lại. Kết nối lại mạng để
   đối soát thời lượng dùng chung và gửi bằng chứng khôi phục/khoảng trống. Một yêu cầu không hợp lệ
   sẽ làm dừng khởi động; hãy kiểm tra nhật ký dịch vụ, xóa tệp chưa được xử lý
   `%ProgramData%\OGK-Agent\parent-recovery.json` với quyền quản trị viên và chuẩn bị lại
   yêu cầu đúng. Không bao giờ xóa bộ nhớ đệm để lấy hạn mức mới.

Giá trị băm của yêu cầu ngăn việc phát lại để áp dụng lại một lần khôi phục. Một yêu cầu cũ bị sao chép
không thể thiết lập độ tin cậy sau một lần khởi động khác. Khôi phục không bao giờ ghi đè trust pin hay
khóa mã hóa và không bao giờ đặt lại cơ sở dữ liệu máy chủ.

## Ngày, lịch trình và ngoại lệ tạm thời

ID chu kỳ hạn mức vẫn là UUIDv5 của `mmt-quota:{child_id}:{YYYY-MM-DD}`. Agent và
máy chủ dùng chung logic ngày/ranh giới bền vững. Thay đổi múi giờ sẽ ngay lập tức
thay đổi các khung giờ cục bộ của lịch trình, nhưng cách hiểu thời điểm đặt lại hạn mức chỉ có hiệu lực từ
nửa đêm kế tiếp theo múi giờ đặt lại trước đó. Ngày hạn mức mốc cao nhất không thể
giảm đi: di chuyển về phía đông không thể tạo ra hạn mức mới ngay lập tức; di chuyển về phía tây không thể
quay lại một ngày đã dùng hết. Ranh giới đặt lại bền vững tồn tại sau khi khởi động lại.
Các khung giờ lặp lại do DST được đánh giá ở mỗi lần xuất hiện; các khung giờ bị bỏ qua sẽ không bao giờ xảy ra.
Cảnh báo kiểm tra khung giờ cục bộ của ranh giới UTC thực kế tiếp, bao gồm cả các bước nhảy DST.

Phụ huynh tạo ngoại lệ lịch trình tường minh cho thiết bị bằng phiên thông thường
và CSRF token:

```http
POST /api/v1/devices/{device_id}/commands
Content-Type: application/json
X-CSRF-Token: <session CSRF token>

{"action":"schedule_exception","expires_at":"2026-11-30T11:30:00Z"}
```

Thời điểm hết hạn phải là thời gian UTC trong tương lai và tối đa bảy ngày kể từ hiện tại. Lệnh đã xác thực
có phạm vi `device_schedule`, hỗ trợ gửi bền vững/biên nhận xác nhận, đảm bảo thứ tự tuần tự
và có bản ghi kiểm toán phụ huynh/IP kèm thời điểm hết hạn. Ngoại lệ tồn tại sau khi khởi động lại và
tự động hết hạn tại thời điểm đáng tin cậy; các lần gửi cũ hơn không thể gia hạn cho một
ngoại lệ mới hơn. Ngoại lệ này chỉ ghi đè các hạn chế theo lịch trình hàng tuần. Hạn mức, khóa
thủ công, quy tắc ứng dụng/tên miền và các miễn trừ khẩn cấp vẫn giữ thứ tự ưu tiên riêng.
`unlock` vẫn chỉ gỡ khóa thủ công; `add_15m` vẫn chỉ thay đổi ngân sách ngày dùng chung theo tên.
Để rút ngắn hoặc hủy ngoại lệ, hãy phát hành một ngoại lệ mới hơn với thời điểm hết hạn gần trong tương lai mong muốn.
API này là luồng điều khiển vận hành; việc thay thế rộng bảng điều khiển nằm trong cột mốc được phê duyệt riêng.

## Đo thời gian tên miền trên trình duyệt

Worker của Chrome/Edge chỉ gửi tên miền của tab đang hoạt động và tên tệp trình duyệt đã khai báo
tới `POST /api/v1/extension/pulse`, sử dụng extension bearer token gắn thiết bị có thời hạn 12 giờ hiện có
và không gửi kèm cookie. Không chấp nhận đường dẫn/truy vấn URL, nội dung trang, thời lượng từ phía máy khách,
đồng hồ hay danh tính thiết bị. Dịch vụ thăm dò một bộ chuyển tiếp chỉ dành cho agent mỗi giây một lần,
gắn kết quan sát với trình duyệt đang ở tiền cảnh, và chỉ chấp nhận cục bộ trong tối đa ba giây.
Bộ chuyển tiếp chỉ giữ tên miền đầy đủ trong bộ nhớ tạm thời có giới hạn trong mười giây và kiểm tra lại
trạng thái hết hạn/thu hồi của thông tin xác thực. Thông tin xác thực bị thu hồi, mất liên lạc, cửa sổ bị ẩn,
tín hiệu pulse cũ và các ứng dụng tiền cảnh không được hỗ trợ sẽ quay về ghi nhận theo tệp thực thi.
Bộ đếm thời gian tổng thể của dịch vụ vẫn chạy liên tục mà không cần đăng nhập extension/bảng điều khiển, kể cả khi ngoại tuyến.

Chỉ các khoảng thời gian do dịch vụ đo được khi máy không khóa và không nhàn rỗi mới được đưa vào phân bổ.
Khoảng thời gian theo tên miền **thay thế** khoảng thời gian theo tệp thực thi trình duyệt và không bao giờ cộng thêm vào tổng
thời gian sử dụng màn hình. Báo cáo chỉ chứa tên miền có thể đăng ký (registrable domain) theo PSL tích hợp sẵn.
Bộ đếm quy tắc tên miền và ngân sách danh mục được lưu bền vững theo từng ngày hạn mức đáng tin cậy; tên miền đầy đủ
chỉ được dùng tạm thời để chọn quy tắc/danh mục cụ thể nhất. Số lượng truy vấn DNS không tạo ra
thời lượng sử dụng. Bộ đếm tên miền/danh mục hằng ngày được đặt lại cùng chu kỳ với
thời gian tổng thể. Các miễn trừ khẩn cấp luôn đứng đầu tiên. Quan sát từ extension chỉ cung cấp
dữ liệu phân bổ, không bao giờ có quyền bổ sung hay gia hạn hạn mức.

## Phạm vi xác minh

[Bộ kiểm thử hồi quy ngoại tuyến/thời gian](../backend/tests/test_offline_timing.py), các
[bài kiểm thử dịch vụ](../backend/tests/test_agent_service.py),
[bài kiểm thử thực thi](../backend/tests/test_agent_enforcement.py) hiện có và cả hai bộ kiểm thử
extension bao phủ các luồng đã triển khai, cơ chế thử lại, quyền sở hữu, DST/múi giờ, dung lượng hàng đợi,
khôi phục, thay thế tên miền và hết hạn lịch trình. Các phép đo trên máy ảo Windows vật lý
vẫn còn chờ thực hiện: mất mạng/khởi động lại/kết nối lại, ngủ/khởi động lại, hạn mức ba phút,
ranh giới lịch trình năm giây và độ lệch thời gian ±30 giây/giờ. Các cổng phát hành Windows của các cột mốc khác
như dịch vụ Windows, `DPAPI`/ACL, hiển thị khay hệ thống, chứng chỉ trình duyệt và đóng gói vẫn được
ghi nhận trong [docs/progress.md](./progress.md) và [docs/audit.md](./audit.md).

Mốc kiểm thử lịch sử của Cột mốc 9–10 (2026-11-30, macOS arm64, CPython 3.13.7):
`.venv/bin/python -m pytest -v` **297 passed trong 31.27 giây**;
`node --test browser-extension/tests/*.test.cjs` **9 passed**. Để xem các mốc kiểm thử tự động hiện tại
và các phép đo `AMD64` gốc đang chờ thực hiện (`F-P0-05`),
xem [docs/progress.md](./progress.md) và [docs/windows-acceptance.md](./windows-acceptance.md).
