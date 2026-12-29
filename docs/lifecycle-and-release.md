# Vòng đời dữ liệu, sử dụng hợp pháp và vận hành phát hành

Tài liệu này triển khai SPEC F3/F5 cùng các quyết định đã xác nhận số 5, 34 và 35. Cách diễn giải ngoại tuyến
được phê duyệt là xóa ngay lập tức trên máy chủ kèm theo trạng thái chờ xóa hiển thị công khai trên agent
cho đến khi kết nối lại và xác thực thành công; một thiết bị không thể liên lạc không thể bị xóa
đồng bộ ngay lập tức. Xem [danh mục quyền riêng tư](../PRIVACY.md),
[nghiệm thu Windows](./windows-acceptance.md), và [các giao ước truyền thông](../shared/contracts/README.md).

## Sử dụng minh bạch, hợp pháp

Chỉ sử dụng trên hệ thống cài đặt hộ gia đình/phòng lab do phụ huynh kiểm soát và trên các máy tính mà
chủ sở hữu đã cho phép cài đặt. Thu thập và ghi nhận sự đồng ý có hiểu biết của phụ huynh/người giám hộ
trước khi đăng ký thiết bị; giải thích rõ mục đích, các trường dữ liệu được thu thập, thời gian lưu giữ,
quy tắc, quyền truy cập khẩn cấp và quyền xóa dữ liệu cho trẻ bằng ngôn ngữ phù hợp lứa tuổi,
đồng thời cung cấp giao diện báo cáo/nhật ký kiểm toán và khiếu nại cho trẻ. Tuân thủ pháp luật hiện hành,
bao gồm tham chiếu của SPEC tới Nghị định 13/2023 của Việt Nam; bước đăng ký thiết bị chỉ là điểm kiểm tra
đồng thuận, không thay thế việc đánh giá yêu cầu pháp lý tại địa phương. Khi trình diễn trong phòng lab,
chỉ sử dụng người trưởng thành đồng ý tham gia và danh tính trẻ giả lập. Không thử nghiệm trên trẻ em thật
hoặc máy tính của người khác khi chưa có sự đồng ý.

Nghiêm cấm giám sát ngầm, dịch vụ/biểu tượng ẩn, kiểm tra tin nhắn/email/tài liệu,
chụp ảnh màn hình, ghi lại phím gõ (keystroke logging), chặn giải mã TLS tùy tiện và thu thập đo đạc từ bên thứ ba.
Không kích hoạt các thành phần kiểm tra nội dung kiểu cũ.
Công khai việc khởi động agent và biểu tượng khay hệ thống hiển thị; nếu không thể duy trì
trạng thái hiển thị, agent sẽ dừng thu thập/thực thi sau thời gian khôi phục có giới hạn. Các chức năng
khẩn cấp của hệ điều hành và các miễn trừ bất biến dành cho trường học/111/cứu hộ luôn là bắt buộc.
Cơ chế khóa màn hình gốc của Windows tự nó không cung cấp quyền truy cập web: cần trình diễn
đường dẫn khẩn cấp thay thế đã được tài liệu hóa trước khi chấp nhận cách diễn giải đó cho SPEC NT6.

## Vận hành lưu giữ dữ liệu

Vòng đời chính của backend khởi chạy tiến trình dọn dẹp lưu giữ (retention worker) ở cả bản cài đặt đã cấp phát v1
và bản cũ. Worker chạy ngay lập tức, sau đó chạy mỗi giờ một lần trong một luồng nền
với giao dịch SQLite mới. Nếu lỗi, worker ghi log lỗi và thử lại vào giờ tiếp theo; cần theo dõi nhật ký đó cục bộ.
Không cần ghi log nội dung yêu cầu (request body) hay dịch vụ giám sát bên ngoài. Ở mỗi lượt chạy định kỳ,
hệ thống xóa các bản ghi hoạt động cũ hơn hẳn 90 × 86400 giây UTC; bản ghi đúng tại mốc cắt vẫn được giữ lại.
Độ trễ định kỳ tối đa là một giờ khi máy chủ hoạt động bình thường. Máy chủ bị dừng sẽ tự dọn dẹp khi khởi động lại.

Dữ liệu phân bổ tên miền của hoạt động (`v1_domain_attribution`) và siêu dữ liệu hoạt động bổ sung
(`v1_activity_metadata`) được xóa trước tiên. Nhật ký kiểm toán và yêu cầu
(bao gồm các yêu cầu đang chờ duyệt) được lưu giữ 90 ngày; trạng thái yêu cầu (`v1_request_states`)
và ngữ cảnh yêu cầu có cấu trúc (`v1_request_contexts`) được xóa cùng với yêu cầu.
Các yêu cầu cũ trước giao ước không có ngày tháng sẽ hết hạn ngay lượt đầu tiên vì không thể xác định tuổi.
Dữ liệu chẩn đoán bảo mật được lưu 30 ngày, khớp với cửa sổ tải lên hiện có.
Hoạt động/cảnh báo/yêu cầu kiểu cũ cũng áp dụng quy tắc dọn dẹp 90 ngày tương tự.
Các phiên trình duyệt/quyền truy cập hết hạn và cửa sổ giới hạn tốc độ IP sẽ được dọn sạch.
Phiên bản chính sách, bộ đếm hạn mức, biên nhận lệnh, danh tính đã đăng ký,
và ảnh chụp danh sách ứng dụng không chứa đường dẫn (`v1_device_app_inventory`) được giữ lại
để vận hành hồ sơ và chống phát lại cho đến khi hồ sơ bị xóa; chúng không chứa
lịch sử đối tượng hoạt động ngoài các bản ghi có thời hạn riêng.

Để chạy ngay một lượt dọn dẹp khi đã cấu hình MMT_DB_PATH và các khóa của máy chủ:

```sh
python -m backend.scripts.retention
```

Lệnh này dùng chung giao dịch với worker, chỉ in ra số lượng bản ghi đã xóa, và không bao giờ
tạo lược đồ, khởi tạo dữ liệu mẫu, hỏi mật khẩu hay đặt lại cơ sở dữ liệu. Đảm bảo đã tạo
lược đồ bổ sung một cách tường minh bằng `python -m backend.scripts.database
create-schema` trước khi triển khai. Bảng xóa sạch mới không yêu cầu thay đổi cột
hay di chuyển dữ liệu cũ. Không chạy lệnh seed/reset trên một bản cài đặt đang sử dụng.

## Xóa toàn bộ dữ liệu của con

Trên bảng điều khiển phụ huynh, chọn hồ sơ của con, chọn **Xóa toàn bộ dữ liệu của con
tôi**, đọc kỹ xác nhận xóa không thể hoàn tác và chấp nhận. Quyền sở hữu,
vai trò phụ huynh, phiên đăng nhập và CSRF đều được máy chủ kiểm tra. Một giao dịch `BEGIN IMMEDIATE` duy nhất
sẽ xóa hoạt động, phân bổ tên miền, siêu dữ liệu hoạt động, dữ liệu bảo mật/kiểm toán,
yêu cầu/trạng thái/ngữ cảnh, hạn mức/lượt cộng giờ, chính sách, lệnh, bản ghi ghép nối, tài khoản và phiên xem của con,
mã PIN, quyền truy cập extension, danh sách ứng dụng thiết bị,
thông tin xác thực truy cập/làm mới của thiết bị và thiết bị, sau cùng là hồ sơ của con. Nếu giao dịch thất bại,
toàn bộ thao tác sẽ được hoàn tác (rollback). Hồ sơ của anh/chị/em khác và hộ gia đình khác không bị ảnh hưởng.
Bộ chuyển tiếp trình duyệt tạm thời cũng được xóa sạch.

Chỉ các bản ghi bia mộ xóa tối giản (minimal wipe tombstones) còn tồn tại: ràng buộc mờ giữa thiết bị/yêu cầu xóa/phụ huynh,
thời điểm yêu cầu, lệnh xóa gắn thiết bị, giá trị băm của các bí mật thiết bị đã cấp trước đó,
và thời điểm nhận biên nhận/hoàn tất sau này. Lệnh xóa của chúng chỉ giữ lại
ràng buộc mờ của con mà thiết bị cần; nó không chứa tên của con,
hoạt động, phản hồi, mã PIN, dấu vân tay hay bất kỳ quyền xác thực thông thường nào.
Chúng nằm tách biệt với các bảng thiết bị đã xóa và không thể cấp quyền đăng ký,
làm mới token, tải chính sách, xem báo cáo, tải dữ liệu lên, mở phiên của con hay gửi pulse extension.

Sau khi một yêu cầu thông thường nhận mã 401, agent sử dụng bí mật làm mới được bảo vệ cục bộ của mình
qua cùng kênh truyền TLS đã ghim pin để chỉ tải về đúng lệnh xóa gắn với thiết bị đó.
Một bí mật cũ đã hết hạn hoặc bị thu hồi được cố ý cho phép dùng cho mục đích duy nhất này
để thiết bị đã gỡ bỏ/ngoại tuyến lâu ngày hoặc có vòng xoay token không rõ ràng
vẫn có thể tự xóa sạch bộ nhớ đệm của nó. Thời gian máy chủ được đối soát trước khi
áp dụng lệnh xóa. Lệnh có cửa sổ truyền tải 100 năm, không đi kèm gia hạn chính sách
hay quyền thực thi hạn chế. Phụ huynh sẽ thấy trạng thái **pending wipe**
cho đến khi nhận được biên nhận `applied` khớp chính xác ràng buộc. Biên nhận thất bại vẫn giữ trạng thái chờ;
biên nhận trùng lặp giống hệt được chấp nhận, biên nhận xung đột bị từ chối.
Một phiếu xóa trước đó đang trên đường truyền tại thời điểm xóa hồ sơ chỉ giữ lại đúng ràng buộc biên nhận của nó,
nhờ vậy việc xóa hàng đợi lệnh thông thường không thể bỏ rơi một agent
đã tự xóa xong. Agent không thể tải chính sách hay tải dữ liệu lên.
Biên nhận vượt qua lỗi mạng tạm thời trong bản ghi bia mộ đã mã hóa của agent và
được thử gửi lại khi khởi động lại dịch vụ. Biên nhận tối giản đã hoàn tất trên máy chủ hết hạn
sau 90 ngày. Các bia mộ đang chờ (pending tombstones) không tự động hết hạn. Đối với thiết bị bị mất vĩnh viễn/ngoại tuyến mãi mãi,
cần giữ nguyên trạng thái đang chờ và thực hiện xóa cục bộ bởi quản trị viên hoặc hủy ổ đĩa trước khi xác nhận hoàn tất.

Cơ chế cách ly (quarantine) là **từ chối mà không lưu tải trọng**: thông tin xác thực thông thường đã bị xóa,
do đó mọi sự kiện đến muộn, yêu cầu, thời lượng, tải lên bảo mật, làm mới token và pulse extension
đều nhận mã 401 trước khi bất kỳ dữ liệu nào được lưu. Không có tải trọng bị từ chối nào của trẻ được giữ lại
trong kho lưu trữ cách ly. Một hồ sơ mới sẽ nhận các UUID mới và thông tin xác thực mới;
nó không thể kích hoạt lại các danh tính đã xóa. Quá trình xóa bộ nhớ đệm của agent dọn sạch hộp thư đi,
vùng cách ly, chính sách, thông tin xác thực, bộ đếm và lịch sử, thực hiện checkpoint/truncate
`SQLite WAL` và vacuum cơ sở dữ liệu. Chỉ bằng chứng biên nhận xóa đã xác thực và nhật ký khôi phục DNS
(được sao lưu dạng không bí mật `dns-settings-journal.json` dưới ACL của SYSTEM/Admin song song với trạng thái SQLite của `LocalSystem`
để việc khôi phục khi gỡ cài đặt vẫn hoạt động ngay cả khi dịch vụ đã dừng) được giữ lại; cấu hình mạng phải được
khôi phục trước khi xóa dữ liệu gỡ cài đặt, và quá trình gỡ cài đặt sẽ báo lỗi
(mã thoát `2`) thay vì báo thành công âm thầm nếu khôi phục DNS thất bại.

Xóa trên máy chủ có nghĩa là xóa logic khỏi cơ sở dữ liệu đang hoạt động trong giao dịch đã cam kết.
Chế độ `secure_delete` của SQLite xóa sạch các trang đã giải phóng, nhưng các tiến trình đọc WAL đang mở,
ảnh chụp hệ thống tệp (filesystem snapshots) và phần cứng lưu trữ nằm ngoài phạm vi xóa logic.
Sau khi các tiến trình đọc kết thúc, quản trị viên có thể chạy `PRAGMA wal_checkpoint(TRUNCATE)`
trên cơ sở dữ liệu đang hoạt động. Sử dụng ổ đĩa mã hóa và quy trình sao lưu bên dưới;
không tuyên bố xóa sạch ở mức pháp y (forensic erasure) đối với SSD hay các bản sao không được quản lý.

## Sao lưu và thời hạn khôi phục

Hệ thống không có tính năng sao lưu/xuất dữ liệu tự động và không dùng dịch vụ sao lưu bên thứ ba.
Mặc định: không sao lưu. Nếu quản trị viên chủ động chọn sao lưu, chỉ sử dụng một thư mục cục bộ đã mã hóa,
có kiểm soát truy cập trên máy chủ gia đình/phòng lab. Sử dụng API sao lưu trực tuyến của SQLite
hoặc dừng máy chủ gọn gàng; sao chép một cơ sở dữ liệu đang chạy mà không kèm tệp WAL không phải là bản sao lưu hợp lệ.
Các khóa mã hóa/ký được bảo vệ riêng biệt, không bao giờ nhúng trong kho lưu trữ công khai hay trong gói agent.

Duy trì một bảng kiểm kê cục bộ ghi nhận thời điểm tạo theo UTC, chủ sở hữu, đường dẫn đã mã hóa và
hạn sử dụng cứng là bảy ngày. Kiểm tra bảng kiểm kê này hằng ngày và trước/sau mỗi lần
sao lưu; xóa các bản lưu trữ, ảnh chụp, bản sao nhân bản và bản sao khôi phục tạm thời đã hết hạn,
bao gồm cả bản sao trong thùng rác. Không bao giờ kéo dài thời hạn bằng cách sao chép/cập nhật dấu thời gian của bản lưu trữ.
Không cho phép các bản sao ngoài cơ sở, đồng bộ đám mây hay bên thứ ba không được theo dõi.
Ghi nhận kết quả thành công/thất bại cục bộ mà không kèm tải trọng hoạt động hay yêu cầu.

Khi xóa một hồ sơ, lập tức hủy **toàn bộ các bản sao lưu có trước thời điểm xóa đó**,
bao gồm ảnh chụp và tệp xuất, và chỉ tạo một bản sao lưu sạch mới nếu cần.
Bảng điều khiển không tuyên bố có thể xóa các bản sao do quản trị viên tự quản lý.
Người vận hành bắt buộc phải hoàn thành bước này như một phần của quy trình xóa dữ liệu.
Nếu một phương tiện lưu trữ bất biến không thể xóa chọn lọc, hãy hủy toàn bộ phương tiện đó
hoặc khóa mã hóa chuyên dụng của nó; cho đến lúc đó việc xóa vẫn chưa hoàn tất đối với bản sao lưu.

Trước khi khôi phục, giữ mạng ở trạng thái ngắt kết nối và bảo toàn các bia mộ xóa tối giản đang hiện hành
bên ngoài đích khôi phục dưới quyền ACL của quản trị viên. Từ chối
bất kỳ bản sao lưu nào có trước một lần xóa hoặc đã quá hạn bảy ngày. Không bao giờ khởi chạy một cơ sở dữ liệu cũ
trên mạng LAN chỉ để xem bên trong có gì. Khôi phục vào một cơ sở dữ liệu tạm thời cô lập; chạy quy trình lưu giữ (retention),
xác minh không có hồ sơ/thiết bị/tài khoản hay thông tin xác thực đã xóa nào quay trở lại, và bảo toàn các lệnh xóa đang chờ.
Nếu bằng chứng xóa hiện tại bị mất hoặc không thể xác minh lịch sử của bản lưu trữ, không được khôi phục nó:
hãy cấp phát một bản cài đặt sạch mới và đăng ký lại với sự đồng ý. Các bài kiểm thử khôi phục phải bao gồm
thử khôi phục hồ sơ đã xóa, từ chối bản lưu trữ hết hạn và từ chối tải lên ngoại tuyến.

## Xác minh và cổng hoàn tất

Các bài kiểm thử vòng đời tự động bao phủ API/SQLite gắn kết thực tế có khóa ngoại,
dọn dẹp của worker tại ranh giới 90 ngày, hết hạn yêu cầu/kiểm toán/bảo mật, quyền sở hữu
và CSRF, hoàn tác nguyên tử, xóa nhiều thiết bị, từ chối thông tin xác thực thông thường,
cách ly không lưu tải trọng, biên nhận đang chờ/đã áp dụng/xung đột và xóa sạch bộ nhớ đệm của agent.
Chạy toàn bộ bộ kiểm thử pytest và Node từ thư mục gốc của kho mã nguồn. Đầu ra kiểm thử
và số lượng chính xác được ghi nhận tại [docs/progress.md](./progress.md).

Gói thư mục biên dịch trên Windows và việc thực thi nghiệm thu trên máy Windows vật lý/VM là
các cổng phát hành đang chờ hoàn tất. Phần mềm/sổ tay vận hành này không cấu thành một bản phát hành Windows
đã triển khai và được nghiệm thu. Các cổng đã ghi nhận trước đó của các cột mốc khác vẫn giữ nguyên.
