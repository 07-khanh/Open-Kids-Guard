# OpenGuard Kids (OGK) — Bàn giao Khắc phục Cuối cùng

**Cập nhật:** 2026-12-28  
**Mục đích:** Chuyển giao các hạng mục khắc phục còn lại sau đợt kiểm thử thủ công cho thành viên nhóm và coding agent của họ mà không phụ thuộc vào lịch sử hội thoại của agent trước đó.

## 0. Đường cơ sở bàn giao, trạng thái và khôi phục ngữ cảnh

- Kho mã nguồn: OpenGuard Kids / MMT-Project.
- Nhánh nguồn: `feature/setup-onboarding`.
- Đường cơ sở nguồn bàn giao: `0cf5999dfbf74de87ecade4bfecc72a7a3ac021b` (đã đẩy lên `origin/feature/setup-onboarding`).
- Remote của lập trình viên ban đầu: `https://github.com/07-khanh/Open-Kids-Guard.git`.
- Upstream: `git@github.com:huynhyesen/MMT-Project.git`.
- Nguồn tạo phẩm kiểm thử thủ công gần nhất: `2dc6706`. Mốc này khác với đường cơ sở bàn giao: commit `0cf5999` ghi nhận bằng chứng xác minh vào tài liệu.
- Cột mốc phát triển gần nhất: Giai đoạn 8B.2 của đợt cải tổ quy trình thiết lập ban đầu.
- Lập trình viên trước báo cáo cây làm việc sạch và nhánh đã được đẩy lên trước khi chuẩn bị bản bàn giao này. Cần tự xác minh trạng thái hiện tại thay vì giả định nó chưa thay đổi.
- Đây là đồ án sinh viên đã đóng băng tính năng (feature-frozen) ở giai đoạn khắc phục cuối cùng và chuẩn bị nộp bài. Các bản sửa lỗi UX bắt buộc được liệt kê rõ ràng, bao gồm UX-07, nằm trong phạm vi; các tính năng bổ sung không liên quan thì không.
- Danh sách tồn đọng bên dưới ban đầu được chuẩn bị sau phiên nghiệm thu thủ công nhưng **chưa được gửi cho coding agent trước đó để triển khai**. Không có bản sửa lỗi nào trong danh sách mới này được coi là hoàn tất chỉ vì xuất hiện tại đây. Hãy kiểm tra mã nguồn và lịch sử Git hiện tại cho bất kỳ bản sửa lỗi độc lập nào sau đó.

### 0.1 Trạng thái xác minh và phân biệt giữa các nguồn bằng chứng

Bản build Giai đoạn 8B.2 và đợt xác minh không phá hủy tại `2dc6706` đã ghi nhận PASS cho các kiểm tra SHA-256 đã dàn sẵn, kiểm tra HTTPS và tải xuống thực tế, tạo PIN Phụ huynh và liên kết LAN thành công, kết nối ban đầu và khôi phục origin cũ trên Edge headless, chặn trang web, và kiểm tra ổn định ngắt TLS có mục tiêu (50 yêu cầu HTTPS và 30 lần ngắt đột ngột, không có lỗi hay socket CLOSE_WAIT tồn đọng).

Tài liệu đường cơ sở vẫn đánh dấu nghiệm thu desktop tương tác là NOT TESTED tại thời điểm viết. Phiên kiểm thử thủ công tương tác **sau đó** do người dùng báo cáo trên hai VM Windows ARM64 UTM đã ghi nhận cả các luồng thành công (Phần 7) lẫn các lỗi/vấn đề khả dụng ở Phần 3–6. Các quan sát mới này bổ sung cho tài liệu cũ; chúng không cấu thành kết quả PASS hoàn chỉnh của nghiệm thu tương tác.

- **MT-09:** **VERIFIED PASS trên Windows ARM64** (`4c90f36`, toàn bộ 14 tiêu chí đạt trong kiểm thử tương tác trực tiếp trên `WIN-PVDT5LE5C5D` + 0 lỗi Event Log + 5 lần chuyển `session_changed` sạch sẽ; vẫn bắt buộc tái xác minh trên Windows `AMD64` gốc theo `F-P0-05`).
- **Giai đoạn 2 (`MT-02`, `MT-08`, `MT-03`, `MT-01`):** **`MT-02` & `MT-08` VERIFIED PASS trên Windows ARM64** (toàn bộ 6 kiểm tra tương tác Edge/khởi động lại/ngoại tuyến/kết nối lại đều đạt trên `WIN-PVDT5LE5C5D` + tự động PASS trên macOS & Windows ARM64); **`MT-01` & `MT-03`** tự động PASS (`4e502ad`, `668b431`, `9f2d5c5`, `47f9554`, `b2ba217`) với phần nghiệm thu cài đặt/gỡ cài đặt tương tác chuyển sang Giai đoạn 5; Windows `AMD64` gốc (`F-P0-05`) vẫn OPEN.
- **Giai đoạn 3 (`MT-04`, `MT-05`, `MT-06`, `UX-04`, phần báo cáo của `UX-08`):** **VERIFIED PASS trên Windows ARM64** (`705efee`, `8e8f880`, `fe4b3d9`; toàn bộ 6 kiểm tra hai-VM tương tác đạt trên `1ca3caf` + di chuyển lược đồ bổ sung `v1_activity_metadata` + macOS `517 passed` & Windows ARM64 `238 passed` Python / `42/42` Node); Windows `AMD64` gốc (`F-P0-05`) và các kiểm tra cài đặt/gỡ cài đặt cuối cùng Giai đoạn 5 (`MT-01`, `MT-03`) vẫn OPEN.
- **Giai đoạn 4A (`UX-07`, `UX-08`, `UX-01`–`UX-03`, `UX-12`, `UX-05`, `UX-06`, `UX-09`, `UX-10`, `UX-11`):** **ĐÃ TRIỂN KHAI & TÍCH HỢP TỰ ĐỘNG PASS trên môi trường hai-VM Windows ARM64** (`fa02745`, `0c4422e`, `09de827`, `702af90`, `81bf1b4`, `49cb0a4`, cộng bản sửa tích hợp trực tiếp `458d047`).
  - **Tạo phẩm đã triển khai (bản build khói ARM64, KHÔNG phải AMD64 gốc):** Server `OGK-Server-Setup-arm64.exe` (`efa506f051b3...`, từ `f9e5849`) trên `WIN-OGK-SERVER` (`192.168.64.3`); Agent `OGK-Agent-Setup-arm64.exe` (`e0f9df0048c6...`, từ `458d047`) & `OGK-Agent-Windows.zip` (`c630f2394113...`) nâng cấp tại chỗ trên `WIN-PVDT5LE5C5D` (`192.168.64.2`) và dàn sẵn trong `packages\` của Máy chủ. Bản sao lưu tĩnh trước nâng cấp được giữ tại `C:\Temp\ogk-p4a-backup-20261228\`.
  - **Di chuyển bổ sung & bảo toàn dữ liệu:** `v1_device_app_inventory` và `v1_request_contexts` được tạo sạch trên `ogk.db` hiện có; số bản ghi trước/sau bảo toàn 100% (`v1_accounts: 2`, `v1_children: 1`, `v1_devices: 1`, `v1_policies: 18`, `v1_activity: 2662 → 2666`, `v1_activity_metadata: 53`, `v1_requests: 2`, `v1_audit: 25`, `v1_child_pins: 1`).
  - **Lỗi trực tiếp phát hiện & đã sửa (`458d047`):** Siêu dữ liệu PE Windows 11 (`Microsoft\MicrosoftStartFeedProvider`) chứa một dấu gạch chéo ngược đơn lẻ lọt qua `_PATH_LIKE_RE` và gây `HTTP 422` trên `POST /api/v1/agent/app-inventory`, trong khi `consume_if_changed()` xóa `_dirty` trước khi xác nhận `204`. Đã sửa lọc dấu gạch chéo đơn/OS chung, thêm loại trừ Defender/servicing/Package-Cache, bổ sung khám phá `App Paths` và chuyển cơ chế tải lên sang `peek_if_changed()` + `mark_uploaded()` chỉ sau khi nhận `204`. Sau khi sửa, xác minh trực tiếp 2-VM `POST /api/v1/agent/app-inventory` → `204 No Content`, `v1_device_app_inventory` có dữ liệu (`8` ứng dụng Windows thực, `0` rò rỉ đường dẫn, `0` rò rỉ thành phần hệ thống được bảo vệ, `0` mã băm không hợp lệ).
  - **Tổng kết kiểm thử tự động:** macOS `523 passed, 1 skipped [Windows-only], 0 failed` Python + `45/45` Node + `design-system --check` + `pip check`; Windows ARM64 `239/239` bộ Python Giai đoạn 4A/MT-09/Giai đoạn 2–3 (`+ 54/54` chạy lại ở `458d047`) + `45/45` Node; kiểm tra trực tiếp 2-VM `UX-10`/`UX-11` HTTPS `/kids/` & `HEAD /kids/agent-setup-{arm64,x64}.exe` PASS; `OGKAgentService` `Running` (`Automatic`), DNS proxy lắng nghe trên `127.0.0.1:53` & `[::1]:53`, `0` lỗi OGK Event Log, `0` socket `CLOSE_WAIT` trên cổng `:8008` của Máy chủ.
  - **Đang chờ:** Xác minh tương tác của người dùng cho các luồng công việc Giai đoạn 4A trên hai VM ARM64 đã nâng cấp, các bề mặt ngoài Web Phụ huynh của Giai đoạn 4B (Web Con, trình hướng dẫn/khay Windows, Tiện ích Trình duyệt — tạm dừng chờ người dùng đánh giá Bảng điều khiển Phụ huynh), cài đặt/gỡ cài đặt cuối Giai đoạn 5 (`MT-01`, `MT-03`), và Windows `AMD64` gốc (`F-P0-05`).
- **Giai đoạn 4B (Tinh chỉnh UI/UX Bảng điều khiển Web Phụ huynh):** **ĐÃ TRIỂN KHAI, XÁC MINH TRỰC QUAN & TRIỂN KHAI LÊN VM Máy chủ Windows ARM64 (`WIN-OGK-SERVER`, `192.168.64.3`)** (`9f94feb`, `bf611c2`, `44b2b1d`, `2afa697`, `73eecb2`, `13776dd`).
- **Giai đoạn 4B.1 (Hoàn thiện UI/UX Cuối cùng + Chỉnh sửa Chức năng Bảng điều khiển Web Phụ huynh):** **NGƯỜI DÙNG ĐÃ NGHIỆM THU THỦ CÔNG (2026-12-29)** — đã triển khai lên VM Máy chủ Windows ARM64 (`WIN-OGK-SERVER`, `192.168.64.3`) (`13c8daa`, `b67aa83`, `e667d80`, `6ee0e00`, `e02f1eb`, `00cca2d`).
  - **Bản sao lưu trước triển khai được giữ nguyên:** Nhật ký/DB/tài nguyên trước Giai đoạn 4B tại `C:\Temp\ogk-p4b-diag-20261228\` (cả hai VM); tài nguyên web trước Giai đoạn 4B.1 tại `C:\Temp\ogk-p4b1-backup-20261229\`; `OGK-Server.exe`, `secrets.json` và `ogk.db*` tĩnh trước khi khởi động lại tại `C:\Temp\ogk-p4b1-server-backup-20261229\` trên `WIN-OGK-SERVER`.
  - **Triển khai Máy chủ & Web không phá hủy trực tiếp (`e02f1eb`):** Build lại gói `OGK-Server` ARM64 (`OGK-Server.exe` SHA-256 `DFE82D3847FB...`) từ `e02f1eb` và cập nhật tại chỗ `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` trong khi bảo toàn 100% `C:\Users\khanh\AppData\Local\OGK-Server\` (`ogk.db`, `secrets.json`, `tls\`, `public-trust\`, `packages\`). Khởi động lại sạch `OGK-Server.exe` trong phiên tương tác (`PID 2520` / `PID 9340`); Agent Máy con (`192.168.64.2`) và Tiện ích Trình duyệt lập tức khôi phục đồng bộ `200 OK` / `204 No Content`. Cả 8 mã SHA-256 từ xa (`OGK-Server.exe` + 7 tài nguyên web) khớp từng byte với `e02f1eb`, và `curl -k` xác minh HTTPS trực tiếp `200 OK` trên `/parent/` (`3da0175d...`), `/assets/v1.css` (`6df26c31...`) và `/assets/ogk-terminology.js` (`30128ee0...`).
  - **Các chỉnh sửa chức năng & UX cuối cùng (`e02f1eb`):**
    1. **Ngữ nghĩa báo cáo chặn trang web (`backend/app/services/core_reports.py`, `parent-app/parent-views.js`, `backend/app/assets/v1-reports.js`):** Các chỉ số chặn trang web chính (`blocked_domains`, `blocked_domains_top`, `blocked_attempts`, biểu đồ chặn theo ngày, bảng chi tiết theo ngày) nay CHỈ đếm **các lần điều hướng bị chặn được trình duyệt xác nhận** (`source == 'browser_navigation'`); các bản ghi `blocked_domain` ở tầng DNS/không gán nguồn được lưu riêng trong các trường kỹ thuật DNS (`blocked_dns_requests_total`, `raw_blocked_dns_requests_total`, `blocked_dns_top`) bên trong mục thu gọn `Chi tiết kỹ thuật · Chặn DNS & trình duyệt`. Thêm `has_browser_telemetry` để dữ liệu thiếu tích hợp trình duyệt không bao giờ bị hiển thị sai thành số 0 xác nhận. Xóa `"Gộp trình duyệt & DNS"` và đoạn lưu ý DNS dài.
    2. **Luồng phản hồi Yêu cầu của con theo ngữ cảnh (`backend/app/core_schemas.py`, `backend/app/routers/core.py`, `backend/app/services/dashboard.py`, `parent-app/parent-views.js`, `parent-app/script.js`):** Thay danh sách thả xuống 6 hành động chung chung và khung xanh cố định `"Khi xác nhận..."` bằng điều khiển theo từng loại yêu cầu: tên miền chỉ đọc + `Cho phép trang web` / `Từ chối` cho khiếu nại trang web (tự động gắn mục tiêu); danh tính ứng dụng đã xác minh + `Cho phép ứng dụng` / `Từ chối` cho khiếu nại ứng dụng (bộ chọn phân biệt phiên bản khi có nhiều mã băm đã xác minh); `Tặng thêm 15 phút` cho yêu cầu thêm giờ; `Mở khóa máy` cho yêu cầu mở khóa; xác nhận mục tiêu rõ ràng không đoán mò + `Chỉ gửi lời nhắn` cho yêu cầu cũ không có cấu trúc; lời nhắn phụ huynh tùy chọn (`feedback` không bắt buộc trừ khi chỉ dùng `reply`). Backend thực thi nghiêm ngặt tổ hợp `(request_kind, action, target, device_id, child_id)` hợp lệ và từ chối mục tiêu bị chỉnh sửa hoặc hành động không liên quan với mã `422` (`404` với thiết bị của trẻ khác).
    3. **Mũi tên mở chi tiết trực tiếp cho quy tắc ứng dụng (`parent-app/policy-editor.js`, `backend/app/assets/v1.css`):** Chuyển nút bật/tắt chi tiết kỹ thuật `▾`/`▴` vào cột `ỨNG DỤNG` ngay cạnh tên ứng dụng (`.rules-identity-head` / `.btn-chevron-inline`), để cột `THAO TÁC` chỉ dành riêng cho `Xóa`.
    4. **Chuẩn hóa thuật ngữ ứng dụng hệ thống (`design-system/terminology.json`, sinh lại 17 tài nguyên):** Bổ sung `OGK_TERMS.systemApps` tập trung (`Ứng dụng hệ thống & nền`, `Hiện ứng dụng hệ thống & nền (N)`, `Ẩn ứng dụng hệ thống & nền`) dùng thống nhất trên Báo cáo Hoạt động và `#add-app-modal`.
    5. **Loại bỏ chính xác các câu chữ thừa (`parent-app/parent-views.js`, `parent-app/index.html`):** Xóa `"Tỷ trọng tính trên tổng..."`, `"Gạch ngang mờ: ngày chưa có dữ liệu"`, tên thiết bị khỏi KPI tổng thời lượng & tổng lượt chặn, `"Tỷ trọng trên..."`, `"Áp dụng cho tên miền chính và tên miền con; quy tắc cụ thể hơn được ưu tiên."`, và accordion `"Phạm vi phân loại của từng nhóm nội dung"`.
  - **Xác minh tự động & tương tác (`e02f1eb`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **48 passed, 0 failed, 1 skipped** (Chrome headless bị chặn trong sandbox), bộ backend mục tiêu (`test_v1_dashboards.py`, `test_design_system.py`, `test_pin_extension.py`, `test_trust_rotation.py` gồm các kiểm thử ngữ nghĩa chặn trang web & duyệt yêu cầu theo ngữ cảnh mới) **43 passed, 0 failed** (3 bài không chọn: 2 bài fixture phụ thuộc đồng hồ nửa đêm có sẵn + 1 bài loopback socket sandbox). Xác minh trình duyệt tương tác tại `http://localhost:18008/parent/` (`p4b1f_01`..`p4b1f_11`, `0` lỗi console, `0` tràn ngang ở `1440×900` & `390×844`) xác nhận toàn bộ phần xóa văn bản thừa, chặn trang web chỉ từ trình duyệt, mũi tên ứng dụng trực tiếp, nút bật/tắt chuẩn hóa, duyệt `wikipedia.org` không cần lời nhắn đầu-cuối, cuộn hộp thoại Thêm ứng dụng và độ tương phản hover lịch tuần (đồng thời phát hiện/sửa chiều cao flex-basis dọc của `.inbox-response-row > input` trên di động).
  - **Suy thoái chức năng chưa giải quyết đã biết (ghi nhận trung thực, KHÔNG che giấu bằng UI):** Hiện tượng Agent thi thoảng báo ngoại tuyến / trạng thái trực tuyến-ngoại tuyến không nhất quán giữa Bảng điều khiển Phụ huynh và Khay Máy con gốc quan sát thấy ở Giai đoạn 4A vẫn **OPEN**. Nghiệm thu tương tác Giai đoạn 4A, `MT-01`, `MT-03` và `F-P0-05` (`AMD64`) vẫn **OPEN**.
- **Giai đoạn 4B.2 (Đồng bộ UI & Hoàn thiện Cuối cùng Web Con "Góc của con"):** **NGƯỜI DÙNG ĐÃ NGHIỆM THU THỦ CÔNG (2026-12-29)** — đã triển khai lên VM Máy chủ Windows ARM64 (`WIN-OGK-SERVER`, `192.168.64.3`) (`9f6d345`, `55506f7`).
  - **Bản sao lưu trước triển khai được giữ nguyên:** 8 tệp frontend tĩnh trước đó được sao lưu tại `C:\Temp\ogk-p4b2-static-backup-20261229\` trên `WIN-OGK-SERVER`.
  - **Triển khai tĩnh không phá hủy trực tiếp (`9f6d345`):** Không cần thay đổi mã Python backend (`OGK-Server.exe` tiếp tục chạy liên tục không gián đoạn; bảo toàn 100% `ogk.db`, tài khoản, hồ sơ, ghép đôi, cấu hình, chứng chỉ và chính sách đang hoạt động). Cập nhật 8 tài nguyên tĩnh (`child-app/{index.html,v1.html,child.css,child-views.js,v1.js,request-submit.js}`, `backend/app/assets/v1-reports.js`, `parent-app/parent-views.js`) trong `C:\Users\khanh\AppData\Local\Programs\OGK-Server\_internal\`. Đã xác minh toàn bộ 8 điểm cuối HTTPS trực tiếp trên `https://192.168.64.3:8008` trả về `200 OK` với mã SHA-256 khớp từng byte (`3a1953db...`, `fad427f5...`, `ab0d3e24...`, `2a34fd05...`, `fde891c9...`, `5ca93493...`, `b2051eed...`).
  - **Các tinh chỉnh đã triển khai (`9f6d345`):**
    1. **Đăng nhập của Con (`child-app/index.html`, `v1.html`, `child.css`):** Tiêu đề `"Đăng nhập"`, thẻ điền sẵn thiết bị trung thực `"Đã điền mã thiết bị"` với `"Đổi thiết bị"` tách ra ngoài thẻ, câu ngắn gọn `"Quên mã PIN? Nhờ bố mẹ đặt lại nhé."`, giữ nguyên xác thực PIN/kiểm tra hợp lệ/mở `?device_id=` từ Khay.
    2. **Trang chủ Hero, Thẻ Tiện ích, Lịch trình & Hành động Nhanh (`child-views.js`, `v1.js`, `child.css`):** Thống nhất thời lượng tiếng Việt tự nhiên (`6 giờ 21 phút`, `6 giờ 40 phút`, `20 phút`), bỏ thẻ thừa `"Mức đã dùng"` (còn 2 ô bằng nhau: `Đã dùng hôm nay`, `Giới hạn hôm nay`), đơn giản hóa huy hiệu (`Máy tính hoạt động`, `Trong giờ được phép`), đơn giản hóa thẻ tiện ích (`Tiện ích trình duyệt` + huy hiệu trạng thái trung thực + hàng đã kết nối gọn; chuyển ghi chú độc lập Agent vào ngăn trợ giúp), đồng bộ màu lịch 24h với kim dọc thời gian hiện tại nổi bật (`.child-now-pin`), bỏ phụ đề ở hành động nhanh, đổi tên thành `"Yêu cầu gần đây"` và sắp xếp mới nhất trước.
    3. **Báo cáo Sử dụng & Hàm Hỗ trợ Dùng chung (`backend/app/assets/v1-reports.js`, `parent-app/parent-views.js`, `child-views.js`):** Trích xuất `isSystemOrInternalApp`, `normalizeReportAppLabel` và `buildAppDisambiguationInfo` vào tệp dùng chung `v1-reports.js` (tái sử dụng đồng nhất cho cả Phụ huynh & Con, không gây suy thoái phía Phụ huynh). Mục Sử dụng của Con đổi tên thành `"Lịch sử sử dụng"` / `"Thời gian sử dụng"`, ẩn tổng hợp tuần thừa ở khung 7 ngày (giữ ở khung 28 ngày kèm hiển thị trung thực thiếu dữ liệu), tách `"Ứng dụng hệ thống & nền (N)"` vào mục thu gọn, hiển thị `(dữ liệu cũ)` & tên thân thiện (`Windows Terminal`, `PuTTY`), dùng thanh xanh cho ứng dụng & thanh vàng cho trang web (`"Thời gian trên trang web"`), đưa ghi chú quyền riêng tư trang web vào mục thu gọn `"Quyền riêng tư của con"`.
    4. **Trình soạn Yêu cầu Có Cấu trúc (`child-app/index.html`, `v1.js`, `request-submit.js`):** Thanh chọn kiểu câu thường (`Xin thêm giờ`, `Báo chặn nhầm`), `"Lời nhắn của con"`, gợi ý và trường mục tiêu theo loại yêu cầu (bộ chuẩn hóa tên miền `Trang web` + chọn nhanh tên miền bị chặn/hỏi; danh sách thả xuống tên thân thiện cho `Ứng dụng` bị chặn gắn đúng `process_name` mà không cần nhập `.exe`/mã băm), gửi kèm `target_type` có cấu trúc tương thích luồng duyệt theo ngữ cảnh của Bảng điều khiển Phụ huynh.
    5. **Quy tắc & Nhật ký Thay đổi Thân thiện với Trẻ (`child-views.js`, `v1-reports.js`):** Xóa `"Giới hạn giúp em cân bằng..."`, đồng bộ `"Ứng dụng & Trang web"` và `OGK_TERMS.categories` chuẩn (`Giải trí`, `Chưa phân loại`, `Không phù hợp lứa tuổi`), bổ sung hiển thị giới hạn riêng từng ứng dụng/tên miền, và tái sử dụng `describeAuditEntry` với định dạng thân thiện không lặp (`Thay đổi giới hạn ngày thường` → `3 giờ 20 phút → 6 giờ 40 phút`, `Chặn ứng dụng PuTTY` → `Được phép → Đang chặn`, không hiện số phiên bản, không hiện `"2 quy tắc → 2 quy tắc"`, không lặp `"Đã từ chối (Từ chối yêu cầu)"`).
  - **Xác minh (`9f6d345`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **49 passed, 0 failed, 1 skipped** (Chrome headless bị chặn trong sandbox), bộ backend mục tiêu (`test_v1_dashboards.py`, `test_design_system.py`, `test_pin_extension.py`, `test_trust_rotation.py`) **43 passed, 0 failed** (trừ các bài fixture phụ thuộc đồng hồ nửa đêm có sẵn lúc `01:58 UTC+7` và bài loopback sandbox). Xác minh trình duyệt tương tác tại `http://localhost:18008` (`p4b2_01`..`p4b2_11`, `0` lỗi console, `0` lỗi trang) xác nhận đăng nhập trực tiếp + điền sẵn từ Khay, cả 4 tab Web Con, chuyển đổi khung 7 ngày/28 ngày, gửi khiếu nại `example.org` có cấu trúc đầu-cuối phản ánh vào hộp thư yêu cầu của Phụ huynh, và **`0px` tràn ngang trên cả 24 tổ hợp tab × khung hình (`1920`, `1440`, `1280`, `1024`, `768`, `390`)**.
  - **Các cổng còn mở (ngoài nghiệm thu Web UI):** Lệch trạng thái ngoại tuyến/trực tuyến thi thoảng của Agent, nghiệm thu tương tác Giai đoạn 4A, các bề mặt ngoài Web còn lại (nếu có lịch), `MT-01`, `MT-03`, và `F-P0-05` (`AMD64`) vẫn **OPEN**.
- **Giai đoạn 4B.4 (Đồng bộ UI & Hoàn thiện Tiện ích Trình duyệt):** **NGƯỜI DÙNG ĐÃ NGHIỆM THU THỦ CÔNG (2026-12-29)** — đã triển khai trên môi trường hai-VM Windows ARM64 (`42c4007`, `385c7d9`).
  - **Bản sao lưu trước triển khai được giữ nguyên:** Các thư mục Tiện ích trước đó sao lưu tại `C:\Temp\ogk-p4b4-ext-backup-20261229\` (`Phase2` & `Phase3`) trên `WIN-PVDT5LE5C5D` (`192.168.64.2`); `ogk.db*` tĩnh/trước khi dừng, `secrets.json` và `OGK-Server.exe` cũ sao lưu tại `C:\Temp\ogk-p4b4-server-backup-20261229\` trên `WIN-OGK-SERVER` (`192.168.64.3`).
  - **Triển khai không phá hủy trực tiếp (`42c4007`):**
    - Triển khai các tệp Tiện ích đã xác minh (`notices.html`, `notices.css`, `notices.js`, `blocked.html`, `blocked.js`, `tokens.css`, `ogk-design.js`, `worker.js`) vào cả hai thư mục Edge chưa đóng gói đang hoạt động trên `WIN-PVDT5LE5C5D` (`C:\OGK-UX-Review\OGK-Browser-Extension-Phase3` cho `OGKChild` và `Phase2` cho `khanh`), khớp SHA-256 `42c4007` từng byte.
    - Build lại gói `OGK-Server` ARM64 (`OGK-Server.exe` SHA-256 `0C495BB160681E885E77763037C12A2BF2132CD8161FDACF0AE1FCA4F498D168`) gồm điểm cuối bổ sung tối thiểu đã được người dùng duyệt `GET /api/v1/extension/notices?source=browser_navigation` + siêu dữ liệu `delivery_id`/`source`, hoán đổi tại chỗ `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` trong khi bảo toàn 100% `C:\Users\khanh\AppData\Local\OGK-Server\` (`ogk.db`, `secrets.json`, `tls\`, `public-trust\`), khởi động lại trong phiên tương tác `SessionId 1` (`PID 5692` / `8268`), và xác minh mã băm HTTPS `200 OK` trực tiếp cùng kết nối lại ngay của Agent/Tiện ích Máy con.
  - **Các tinh chỉnh đã triển khai (`42c4007`):**
    1. **Bộ lọc backend bổ sung tối thiểu (`backend/app/routers/core.py`):** `GET /api/v1/extension/notices` left-join với `v1_activity_metadata`, trả về `delivery_id` và `source`, hỗ trợ `?source=browser_navigation` để lịch sử chặn trình duyệt không bao giờ lẫn đợt DNS nền hay bản ghi `blocked_app` desktop (bảo toàn tương thích ngược mặc định).
    2. **Trạng thái popup gọn & ánh xạ trạng thái chính xác (`browser-extension/notices.{html,css,js}`):** Thay thẻ dài dòng (`v21`, hạn ngoại tuyến cố định, đoạn văn độc lập Agent) bằng thẻ gọn gồm biểu tượng + tiêu đề + phụ đề ánh xạ trung thực với máy trạng thái `worker.js` thực tế (`Đang bảo vệ` / `Đã đồng bộ quy tắc`, `Đang đồng bộ`, `Bảo vệ ngoại tuyến` kèm hạn, `Chưa kết nối`, `Cần kiểm tra`). Chỉ hiển thị hạn ngoại tuyến khi đang ngoại tuyến hoặc sắp hết hạn trong vòng 24 giờ.
    3. **Dải an toàn gọn & nút hành động Web Con phía dưới:** Thay đoạn văn bằng dải gọn 2 hàng (`Trang học tập & an toàn · Luôn mở`, `Hỗ trợ trẻ em · 111`) và nút chân trang thống nhất `"Mở Góc của con"` dùng origin tin cậy đã ghim + `?device_id=` (không mã hóa cứng IP, giữ nguyên khôi phục `"Đổi địa chỉ máy chủ đã lưu"` khi ngắt kết nối/hết hạn).
    4. **Lịch sử chặn chỉ trình duyệt với khử trùng theo ID sự kiện & gộp theo tên miền:** Đổi tên thành `"Trang web bị chặn gần đây"`, thay các thẻ đơn lẻ nặng nề bằng một khung danh sách ngăn cách gọn, bỏ dòng lặp `"Trang web bị chặn"` ở mỗi hàng, khử trùng nghiêm ngặt theo `delivery_id`/`id` tin cậy, và gộp các sự kiện lặp riêng biệt theo tên miền với huy hiệu `×N` giữ nguyên toàn bộ mốc thời gian gốc.
    5. **Đồng nhất xưng hô trên trang bị chặn (`browser-extension/blocked.{html,js}`):** Thống nhất cách xưng hô `"Con"` và định dạng thời lượng tiếng Việt tự nhiên (`X giờ Y phút`) trong khi giữ nguyên các luồng `"Báo chặn nhầm"` / `"Gửi yêu cầu xin phép"` / `"Quay lại"`.
  - **Xác minh (`42c4007`):** `design-system/generate.py --check` (`17/17`), `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs` **50 passed, 0 failed, 1 skipped** (Chrome headless bị chặn trong sandbox), `pytest -q backend/tests/test_pin_extension.py backend/tests/test_design_system.py` **16 passed, 0 failed**. Xác minh trình duyệt tương tác (`http://localhost:18009`, `p4b4_01`–`p4b4_07`) xác nhận `0` lỗi console/trang và `0px` tràn ngang trên các trạng thái `connected`, `long_history`, `offline`, `disconnected` (+ đặt lại origin), `expired`, `syncing`, và `blocked.html`.
  - **Các cổng còn mở (ngoài UI Tiện ích đã nghiệm thu):** Lệch trạng thái ngoại tuyến/trực tuyến thi thoảng của Agent, nghiệm thu tương tác Giai đoạn 4A, `MT-01`, `MT-03`, và `F-P0-05` (`AMD64`) vẫn **OPEN**.
- **Giai đoạn 5A Bước 1 (Ổn định Lõi Agent & Đồng bộ — `P5-P0-02`, `P5-P1-01`, `P5-P2-01`, `P5-P2-04`):** **ĐÃ TRIỂN KHAI, TỰ ĐỘNG PASS (macOS & Windows ARM64), & TRIỂN KHAI KHÔNG PHÁ HỦY lên VM Máy con Windows ARM64 (`WIN-PVDT5LE5C5D`, `192.168.64.2`)** (2026-12-29; giữ nguyên Đóng băng UI/Tính năng).
  - **Các bản sửa đã triển khai (`agent/app_inventory.py`, `agent/app_enforcer.py`, `agent/local_cache.py`, `agent/sync_engine.py`, `agent/secure_transport.py`, `agent/service_runtime.py`):**
    1. **`P5-P0-02` (An toàn luồng cho `AppInventoryCollector` & `ExecutableHashes`):** Thêm `threading.RLock` bảo vệ các bản đồ dùng chung `_installed`/`_running`/`_version` (không bao giờ giữ khóa trong lúc I/O đĩa/registry/PE/SHA-256) và `ExecutableHashes._cache`, trả về bản sao sâu bất biến từ `snapshot()`, giới hạn `observed_names` theo hợp đồng backend `MAX_OBSERVED_NAMES = 16`, và bảo vệ `mark_uploaded(sig)` khỏi làm mất các cập nhật đồng thời đến trong lúc tải lên.
    2. **`P5-P1-01` (Khay Máy con báo OFFLINE trong khi Bảng điều khiển Phụ huynh báo ONLINE):** Xác nhận ba nguyên nhân gốc — (a) `SyncEngine.outbox_loop()` ghi đè `self.online = False` mà không đánh thức `heartbeat_loop()`, không khôi phục `self.online` hay ghi nhật ký chẩn đoán; (b) các phản hồi HTTP 422/409 theo lô trên `security/batch`, `events/batch`, `agent/appeals`, `agent/app-inventory` thiếu cô lập/cách ly từng mục; (c) nhật ký trực tiếp trên `WIN-PVDT5LE5C5D` (`19:52:43Z`, `20:07:28Z`) xác nhận `httpcore.AsyncConnectionPool` mặc định `keepalive_expiry=None` khi chạy với `timeout_keep_alive=15` của Uvicorn, gây `RemoteProtocolError: Server disconnected without sending a response.` định kỳ khi gửi heartbeat. Khắc phục bằng cách đưa `heartbeat_loop()`/`_quota_heartbeat()` làm chủ sở hữu duy nhất của `self.online`, tách `policy_sync_failed` sau heartbeat khỏi khả năng kết nối máy chủ, cho `outbox_loop()` đánh thức `heartbeat_loop()` (có điều tiết) khi gặp lỗi mạng/5xx mà không ghi đè `self.online`, triển khai cô lập 422/409 theo từng điểm cuối + `LocalCache.quarantine()` mã hóa (bảo toàn payload, tính lũy đẳng, lưu giữ 30 ngày và xóa sạch khi wipe), và đặt `keepalive_expiry=5.0` trong `SecureTransport`.
    3. **`P5-P2-01` (Tính nhất quán của cấp thêm giờ cục bộ `add_15m`):** Ghi lại `issued_at`/`pending_snapshot` trên các khoản cấp giờ đã áp dụng và `server_time`/`synced_grant_ids` trên ảnh chụp `quota` đã lưu; thêm `SyncEngine._unreflected_local_grants()` và `SyncEngine.daily_limit_seconds()` dùng chung (được ủy quyền từ `AgentService._current_daily_limit_seconds()`) để ảnh chụp bị thiếu/cũ và trường hợp mất mạng ngay sau khi cấp giờ đều tôn trọng nhất quán `+900s` giữa Enforcement và Khay Máy con mà không đếm trùng hay rò sang chu kỳ hạn mức mới.
    4. **`P5-P2-04` (Thời gian hồi có giới hạn cho lỗi `AccessDenied`/`OSError`):** Thêm thời gian hồi theo từng tiến trình (`fault_cooldown_seconds=60.0`, `max_fault_entries=256`) và gộp thông báo lỗi chung trong `AppEnforcer.scan()` để lỗi đầu tiên bắn ra ngay, chặn bão 1 Hz, lỗi kéo dài phát lại mỗi 60s, và không ảnh hưởng tới việc chặn ứng dụng.
  - **Xác minh:**
    - Bộ kiểm thử hồi quy mới (`backend/tests/test_phase5a_step1_agent_core.py`): **15/15 passed** trên cả macOS và Windows ARM64 (gồm kiểm thử tải đồng thời 4 luồng).
    - Toàn bộ bộ Python macOS (`541` bài): **539 passed** (`530` trong sandbox + `9` loopback/TLS ngoài sandbox), **1 lỗi có từ trước** (`P5-P1-07`: `test_reports_household_zone_and_dst_interval_split`, chuyển sang Bước 2), **1 skipped** (`pwsh` trên macOS); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`): **170/170 passed** (`test_phase5a_step1_agent_core.py`, `test_agent_enforcement.py`, `test_offline_timing.py`, `test_phase5_windows_fixes.py`, `test_lifecycle.py`, `test_agent_service.py`).
    - Nâng cấp trực tiếp không phá hủy trên ARM64: sao lưu `C:\ProgramData\OGK-Agent` sang `C:\Temp\ogk-p5a1-backup-20261229\`, build `OGK-Agent.exe` (`07F883EA2B24...`), `OGK-Agent-Windows.zip` (`6739e6ccf63a...`), `OGK-Agent-Setup-arm64.exe` (`b3879118a1be...`) (`self-check --no-tk` PASS), nâng cấp tại chỗ qua `install-windows.ps1 -Mode Update -SkipWizard -SkipTkCheck` bảo toàn 100% `C:\ProgramData\OGK-Agent`; xác minh `OGKAgentService` `Running` (`PID 13772`), `--companion` ở `SessionId 1` (`PID 7080`), DNS lắng nghe trên `127.0.0.1:53` & `[::1]:53`, kết nối TLS/WSS `Established` trực tiếp tới `192.168.64.3:8008`, `0` `RemoteProtocolError` / `0` `heartbeat_failed`.
  - **Các cổng còn mở:** Nghiệm thu tương tác của người dùng về độ ổn định trực tuyến/ngoại tuyến của Khay Máy con trên Windows ARM64, Giai đoạn 5A Bước 2–4, và cổng phát hành Windows 10/11 `AMD64` gốc (`F-P0-05`) vẫn **OPEN**.
- **Giai đoạn 5A Bước 2 (Backend, Đồng nhất Chính sách, Yêu cầu của Con & Báo cáo Hoạt động — `P5-P1-03`, `P5-P1-04`, `P5-P1-07`, `P5-P2-07`):** **ĐÃ TRIỂN KHAI & TỰ ĐỘNG PASS (macOS & Windows ARM64)** (2026-12-29; giữ nguyên Đóng băng UI/Tính năng; `MMT-Report` không thay đổi).
  - **Các bản sửa đã triển khai (`backend/app/services/extension_policy.py`, `backend/app/routers/core.py`, `backend/app/services/dashboard.py`, `backend/app/services/core_reports.py`, `parent-app/parent-views.js`, `child-app/v1.js`, `backend/tests/test_v1_dashboards.py`):**
    1. **`P5-P1-03` (Đồng nhất giữa DNS và Tiện ích Trình duyệt):** Cập nhật `build_extension_policy()` để xuất mọi mục `table.categories` có hành động hiệu lực khác `unclassified_action` (cùng các ghi đè miền cha), đảm bảo tên miền `EDUCATION = allow` không bị Tiện ích chặn khi `UNCLASSIFIED` là `block`/`ask`, khớp với `DomainFilter.decision()` trên tên miền gốc/tên miền con, quy tắc tên miền tường minh và miễn trừ NT6.
    2. **`P5-P1-04` (Luồng yêu cầu của con đúng ngữ cảnh):** Bảo toàn `target_type`/`domain`/`process_name`/`block_kind` có cấu trúc trên `POST /api/v1/requests`; tách giới hạn ngày theo trang/nhóm (`block_kind='expired'` -> `request_kind='site_limit'`) và giới nghiêm theo lịch tuần (`block_kind='curfew'` -> `request_kind='schedule'`) trung thực sang `reply`/`deny` (không bao giờ cấp nhầm `add_15m`, `unlock` hay `allow_domain` vĩnh viễn), chống duyệt trùng các yêu cầu cũ trước `RequestState` (`409`), đồng bộ câu chữ/hành động trên Hộp thư Phụ huynh (`parent-views.js`) và Web Con (`child-app/v1.js`) + huy hiệu mục tiêu ứng dụng khép kín.
    3. **`P5-P1-07` (Kiểm thử báo cáo múi giờ/DST tất định):** Xác nhận nguyên nhân gốc nằm ở fixture kiểm thử phụ thuộc đồng hồ thực (`test_reports_household_zone_and_dst_interval_split` đổi `Household.timezone` sau khi phát hành ở `Asia/Ho_Chi_Minh` mà không đóng băng thời gian; `test_report_intervals_...` gửi sự kiện tương lai trong khoảng `00:00–01:58 UTC+7`). Đóng băng mốc thời gian tất định và phát hành chính sách đồng nhất múi giờ trong khi giữ nguyên toàn bộ khẳng định nghiêm ngặt, đồng thời bổ sung kiểm thử hồi quy qua ngày, DST 23h/25h và chuyển ngày về phía tây.
    4. **`P5-P2-07` (Độ chính xác báo cáo hoạt động):** Phân tách `ranked_apps()` để giữ Top 10 ứng dụng người dùng thực song song Top 10 ứng dụng hệ thống/nền sao cho tiến trình shell OS không bao giờ đẩy bật ứng dụng người dùng; giới hạn phạm vi `has_browser_telemetry` (theo từng ngày và theo khoảng) vào các sự kiện trình duyệt đã ghi nhận (`domain_seconds > 0`, `blocked_web_navigations > 0`) hoặc `ExtensionCredential.last_pulse` còn hiệu lực nằm trong đúng cửa sổ ngày đó (không bao giờ lấy trạng thái kết nối hôm nay để khẳng định lịch sử đầy đủ), cùng `parent-views.js` hiển thị `'—'` cho các ngày thiếu dữ liệu trình duyệt.
  - **Xác minh:**
    - Kiểm thử hồi quy mới: **13/13 Python** (`backend/tests/test_phase5a_step2_backend_reports.py`) + **1 Extension JS** (`browser-extension/tests/v1.test.cjs`) + **1 Frontend JS** (`frontend-tests/v1.test.cjs`).
    - Toàn bộ bộ Python macOS (`554` bài): **553 passed, 0 failed, 1 skipped** (`544` sandbox + `9` loopback/TLS ngoài sandbox; `1` bỏ qua `pwsh` macOS); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Toàn bộ bộ Node macOS (`53` bài): **53 passed, 0 failed, 0 skipped** (`51` unit + `2` Chrome thực).
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`, Node + Edge thực): **129/129 Python** (`step2`, `test_v1_dashboards`, `step1`, `test_pin_extension`, `test_dns_proxy`) & **53/53 Node** (gồm `real browser [Edge]`) PASSED; Agent Bước 1 ghi nhận hoạt động liên tục `3+ giờ` (`20:26:41Z`–`23:31Z`) với `0` `RemoteProtocolError` / `0` `heartbeat_failed`.
  - **Các cổng còn mở:** Triển khai `OGK-Server` trực tiếp/xác minh thủ công các bản sửa Bước 2 trên Windows ARM64, Giai đoạn 5A Bước 3–4 (gồm `P5-P2-08`), và cổng phát hành Windows 10/11 `AMD64` gốc (`F-P0-05`) vẫn **OPEN**.
- **Giai đoạn 5A Bước 3 (Web, Tiện ích Trình duyệt & Cache-Control API — `P5-P1-08`, `P5-P2-02`, `P5-P2-06`, `P5-P2-08`):** **ĐÃ TRIỂN KHAI, TỰ ĐỘNG PASS (macOS & Windows ARM64), & TRIỂN KHAI KHÔNG PHÁ HỦY lên môi trường hai-VM Windows ARM64 (`WIN-OGK-SERVER` & `WIN-PVDT5LE5C5D`)** (2026-12-29; giữ nguyên Đóng băng UI/Tính năng; `MMT-Report` không thay đổi).
  - **Các bản sửa đã triển khai (`parent-app/policy-editor.js`, `parent-app/script.js`, `parent-app/parent-views.js`, `child-app/v1.js`, `child-app/child-views.js`, `browser-extension/worker.js`, `backend/app/middleware/cache.py`, `backend/app/core_app.py`):**
    1. **`P5-P1-08` (Đồng nhất kiểm tra hợp lệ `ProcessName`):** Xuất `PROCESS_NAME_RE = /^[A-Za-z0-9_][A-Za-z0-9_. +()-]{0,122}\.exe$/i` trong `parent-app/policy-editor.js` (khớp `shared/contracts/base.py:44` và `child-app/request-submit.js:20`) và tái sử dụng trong `PolicyEditor.validateBeforePublish()` cũng như duyệt `allow_app` của `parent-app/script.js` để tệp thực thi Windows hợp lệ có dấu cách/`+`/`()` hoạt động đồng nhất giữa nhập thủ công và chọn từ danh sách phát hiện trong khi đường dẫn/tên không hợp lệ vẫn bị từ chối.
    2. **`P5-P2-02` (Vòng đời chính sách hết hạn của Tiện ích Trình duyệt):** Cập nhật `loadActiveV1Tracking()`, `emitV1Pulse()`, `syncV1Policy()`, `reconcileV1OnWorkerWake()`, `startup()`, và `getExtensionStatus()` trong `browser-extension/worker.js` để chính sách đệm đã hết hạn lập tức xóa quy tắc DNR (`cached_page_protection: false`, `navigation_enforcing: false`) và báo trạng thái trung thực `state: "expired"` (`reason: "policy_expired"`) trong khi vẫn giữ thông tin xác thực 12h còn hạn trong `v1Session` để tự khôi phục khi máy chủ quay lại; thông tin xác thực hết hạn (`token_expires_at <= now`) hoặc bị thu hồi (`401`) vẫn xóa ngay `v1Session` + DNR (`revoked_or_expired_token`). Đồng thời sửa mock fetch `adult-rules.json` trong `browser-extension/tests/v1.test.cjs` để loại bỏ cảnh báo stderr giả `TypeError: (intermediate value).entries is not a function`.
    3. **`P5-P2-06` (Quản lý trạng thái Web Phụ huynh & Web Con):** Thêm bộ bảo vệ tranh chấp đơn điệu `policyGeneration`/`commandsGeneration`/`deviceAppsGeneration` và `resetDeviceScopedState()` / `resetParentSessionWorkspace()` trong `parent-app/script.js` để `latestDeviceApps`, chính sách và lệnh được xóa sạch khi đổi trẻ, đổi thiết bị, đăng xuất và hết phiên `401`; vẽ lại Hộp thư Yêu cầu khi `loadDeviceApps()` bất đồng bộ hoàn tất (giữ nguyên bản nháp đang gõ); giữ các tab điều hướng chính sách (`[role="tab"]`, `[data-subtab]`, `[data-schedule-mode]`) hoạt động khi `!device.value`; sửa điều hướng lỗi `validateBeforePublish()` (`app_group` → `screen-time`, `category` → `apps-web`/`categories`); sắp xếp yêu cầu chờ trên Tổng quan Phụ huynh mới nhất trước (`parent-views.js:699`); cô lập dự phòng `deviceApps` trong Hộp thư Yêu cầu theo `row.device_id === selectedDeviceId`; xóa `latestBlockedDomains`/`latestBlockedApps` trên Web Con khi đăng xuất/xác thực lại (`child-app/v1.js`); và phân biệt thiếu dữ liệu trình duyệt với 0 lượt dùng web trên cả giao diện Phụ huynh & Con.
    4. **`P5-P2-08` (`Cache-Control: no-store` trên `/api/v1/*`):** Thêm `Cache-Control: no-store` (`Pragma: no-cache`) cho `/api/v1/*` trong `backend/app/middleware/cache.py` và `backend/app/core_app.py`, giữ nguyên header tài nguyên tĩnh và cơ chế lưu ngoại tuyến có chủ đích của Agent/Tiện ích.
  - **Xác minh:**
    - Kiểm thử hồi quy mới: **13/13 Python** (`backend/tests/test_phase5a_step3_web_cache.py`), **1 Extension JS** (`browser-extension/tests/v1.test.cjs`, 0 lỗi stderr), **1 Frontend JS** (`frontend-tests/v1.test.cjs`).
    - Toàn bộ bộ Python macOS (`567` bài): **566 passed, 0 failed, 1 skipped** (`557` sandbox + `9` loopback/TLS/DNS ngoài sandbox; `1` bỏ qua `pwsh` macOS); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Toàn bộ bộ Node macOS (`55` bài): **55 passed, 0 failed, 0 skipped** (`53` unit + `2` Chrome thực, 0 lỗi stderr).
    - Windows ARM64 (`WIN-PVDT5LE5C5D`, CPython `3.13.17`, Node + Edge thực): **142/142 Python** (`step3`, `step2`, `step1`, `test_v1_dashboards`, `test_pin_extension`, `test_dns_proxy`) & **55/55 Node** (`real browser [Edge]` PASS).
  - **Triển khai không phá hủy trên Windows ARM64 & tích hợp trực tiếp (gộp Bước 2 + 3):**
    - Bản sao lưu trước triển khai giữ tại `C:\Temp\ogk-p5a3-backup-20261229\` trên cả hai VM (gồm `ogk.db*` tĩnh & `secrets.json` trên `WIN-OGK-SERVER` và thư mục Tiện ích `Phase2`/`Phase3` trên `WIN-PVDT5LE5C5D`).
    - **`WIN-OGK-SERVER` (`192.168.64.3`):** Triển khai `OGK-Server.exe` build lại (`9453416181D714392E5BBBE3810A91B543F8DEFF1F64C562DC705555F4CC6EC5`, `--self-check --no-tk` PASS) + tài nguyên Web Phụ huynh/Con cập nhật vào `C:\Users\khanh\AppData\Local\Programs\OGK-Server\` bảo toàn `packages\`, `unins000.*` và 100% `C:\Users\khanh\AppData\Local\OGK-Server\` (`v1_accounts: 2`, `v1_children: 1`, `v1_devices: 1`, `v1_policies: 21`, `v1_activity: 3253`, `v1_requests: 4`, `v1_audit: 31`, `v1_child_pins: 1`); khởi động lại trong `SessionId 1` tương tác (`PID 8428` / `12432`); xác minh HTTPS `200 OK` trực tiếp khớp SHA-256 từng byte trên cả 6 tài nguyên web và `Cache-Control: no-store` trực tiếp trên `/api/v1/*`; `SERVER_8008_ESTABLISHED=4`, `CLOSE_WAIT=0`.
    - **`WIN-PVDT5LE5C5D` (`192.168.64.2`):** Giữ nguyên `OGK-Agent.exe` Bước 1 (`07F883EA2B24...`, thời gian chạy `3h42m` với `0` `RemoteProtocolError` trước khi hoán đổi Máy chủ theo kế hoạch) đang chạy; quan sát Agent heartbeat (`200 OK`), WSS (`/api/v1/commands`) và Tiện ích (`/api/v1/extension/pulse` `204` + `/api/v1/extension/policy` `200`) tự động kết nối lại sạch sẽ ngay sau khi Máy chủ khởi động lại; triển khai `worker.js` cập nhật (`541E3C8F8D02...`) vào `OGK-Browser-Extension-Phase2` & `Phase3`; xác minh DNS proxy cục bộ `127.0.0.1:53` phân giải được tên miền NT6 `tongdai111.vn`.
  - **Hạn chế đã biết & cổng còn mở:** `has_browser_telemetry` dựa vào sự kiện trình duyệt đã ghi hoặc `ExtensionCredential.last_pulse` còn hiệu lực (không thể chứng minh các ngày 0 hoạt động trong quá khứ sau khi xoay vòng/hết hạn chứng thực nếu không mở rộng telemetry); `agent/child_tray.py:566` gốc vẫn đảo ngược `requests` (hoãn sang lần build lại Agent ở Bước 4 để giữ nguyên Agent Bước 1); nạp lại/xác minh thủ công tương tác các luồng Tiện ích Edge & Web UI, Giai đoạn 5A Bước 4 (Cài đặt/Đóng gói/Vòng đời), và cổng phát hành Windows 10/11 `AMD64` gốc (`F-P0-05`) vẫn **OPEN**.
- **Giai đoạn 5A Bước 3.1 (Chỉnh sửa UX Cuối cùng & Xử lý Ngày/Giờ Tiếng Việt Độc lập Ngôn ngữ Hệ điều hành — Khóa lại Đóng băng UI):** **ĐÃ TRIỂN KHAI, TỰ ĐỘNG + TRÌNH DUYỆT THỰC (`Chrome` & `Edge en-US`) PASS, & TRIỂN KHAI KHÔNG PHÁ HỦY (không thời gian chết) lên `WIN-OGK-SERVER`** (2026-12-29; `MMT-Report` không thay đổi).
  - **Nguyên nhân gốc đã khắc phục:** (a) `<input type="date">` / `<input type="datetime-local">` gốc hiển thị `mm/dd/yyyy` + `AM/PM` trên Windows/Edge `en-US` và `formatViDateTime()` / `new Date(...)` dùng múi giờ cục bộ của trình duyệt thay vì múi giờ gia đình; (b) lỗi `422: Report range must be within the last ninety household days` phát sinh do dự phòng ngày UTC trong `reportStartBounds()`, `<input type="date">` kích hoạt sự kiện `change` khi đang nhập dở/vượt ngưỡng (`start + (days-1) > today`, đặc biệt khi chọn ngày kèm `"7/28/90 ngày gần nhất"`), tự âm thầm lùi về `baseReport`, và thông báo lỗi toàn cục `#status` không bao giờ tự xóa khi chuyển tab.
  - **Các thay đổi đã triển khai (`backend/app/assets/vi-datetime.js`, `backend/app/assets/v1-reports.js`, `backend/app/assets/v1.css`, `parent-app/index.html`, `parent-app/script.js`, `parent-app/parent-views.js`):**
    1. **Bộ chọn Ngày Tiếng Việt & Giờ 24h Ngoại tuyến (`vi-datetime.js`):** Phân tích/định dạng `dd/mm/yyyy` và giờ 24h `HH:mm` độc lập ngôn ngữ hệ điều hành, chuyển đổi múi giờ IANA của gia đình (`zonedDateTimeToIso`, `getTodayInTimeZone`, `formatDateTimeInTimeZone`), bộ kiểm tra chính xác báo cáo 90 ngày & ngoại lệ 7 ngày, và bảng chọn lịch + giờ 24h ngoại tuyến có chặn biên và hỗ trợ phím Escape/Enter.
    2. **Điều khiển Nhanh trên Tổng quan (`Cho phép ngoài lịch`):** Nâng lên thành ô đồng đều thứ 4 (`Khóa ngay`, `Mở khóa`, `Thêm 15 phút`, `Cho phép ngoài lịch`; 4 cột desktop / 2×2 tablet / 1 cột di động), bỏ ngăn nội tuyến/nút chữ, thêm hộp thoại nhỏ (`Thời điểm kết thúc`, `dd/mm/yyyy` + 24h `HH:mm`, ghi chú ngắn đã xác minh `Giới hạn thời gian mỗi ngày vẫn áp dụng.`, kiểm tra tương lai & ≤7 ngày, chống nhấp đúp), cập nhật gợi ý hộp thư yêu cầu `schedule`, và hiển thị thời điểm hết hạn ngoại lệ đang áp dụng trong KPI thiết bị trên Tổng quan.
    3. **Bộ lọc Thời gian Báo cáo:** Thống nhất `#range` (`7 ngày gần nhất`, `28 ngày gần nhất`, `90 ngày gần nhất`, `Tùy chỉnh`); `Tùy chỉnh` hiển thị `Từ ngày` (bộ chọn `dd/mm/yyyy`), `Khoảng thời gian` (`7 ngày` / `28 ngày`) và nút `Áp dụng`; không gọi API nào khi đang nhập ngày chưa đủ; hiển thị lỗi tiếng Việt trực tiếp cạnh bộ lọc (không bao giờ hiện 422 thô, không âm thầm lùi về `baseReport`, không rò sang tab khác).
    4. **Thống nhất mục mở rộng `Chi tiết kỹ thuật`:** Chuẩn hóa `.rule-details > summary`, `.tech-details summary`, và `.audit-tech-details summary` dùng màu mặc định `--ink-muted`, hover/mở rộng `--ink`, viền focus và màu mũi tên đồng nhất mà không ảnh hưởng liên kết điều hướng.
    5. **Hàng Nhật ký Mở rộng được:** Chuyển `renderAuditHistory()` sang hàng `<details class="audit-row-details">` mở rộng gốc kèm mũi tên phải tinh tế (chỉ hiện khi mở rộng được), bỏ dòng tóm tắt lặp `"Chi tiết kỹ thuật"`, bảo toàn trạng thái đang mở qua các đợt thăm dò nền theo ngữ cảnh trẻ/bộ lọc, và xóa `"Con cũng có thể xem lịch sử này trong Góc của con."` (giữ nguyên tab Quyền riêng tư).
  - **Xác minh & triển khai trực tiếp:**
    - Toàn bộ bộ Python macOS (`568` bài): **567 passed, 0 failed, 1 skipped** (`558` sandbox + `9` loopback/TLS/DNS ngoài sandbox); `pip check` & `design-system/generate.py --check` (`17/17`) PASS.
    - Toàn bộ bộ Node: **56 passed, 0 failed, 0 skipped** trên CẢ macOS (Chrome) và Windows 11 ARM64 (`WIN-PVDT5LE5C5D`, Edge); xác minh E2E trình duyệt thực `--lang=en-US` PASSED trên CẢ macOS Chrome và Windows 11 `msedge.exe` (`0` lỗi console, `0px` tràn ngang ở `1440×900` & `390×844`, màu mục mở rộng mờ `rgb(71, 85, 105)`).
    - Triển khai 6 tài nguyên Web tĩnh (`index.html`, `script.js`, `parent-views.js`, `v1.css`, `v1-reports.js`, `vi-datetime.js`) lên `WIN-OGK-SERVER` (`C:\Users\khanh\AppData\Local\Programs\OGK-Server\_internal\`) kèm sao lưu trước triển khai tại `C:\Temp\ogk-p5a31-static-backup-20261229\` và **không thời gian chết** (`OGK-Server.exe` `PID 8428`/`12432`, DB, Agent, Tiện ích nguyên vẹn 100%); xác minh cả 6 mã SHA-256 HTTPS `200 OK` trực tiếp trên `https://192.168.64.3:8008`.
  - **Đã khôi phục Đóng băng UI.** Cột mốc tiếp theo: Giai đoạn 5A Bước 4 (Cài đặt, Đóng gói & Vòng đời) và Windows `AMD64` gốc (`F-P0-05`).
- **Giai đoạn 5A Bước 4 (Ổn định Cài đặt, Đóng gói & Vòng đời — `P5-P1-02`, `P5-P1-05`, `P5-P2-05`, `P5-P1-06`, Thứ tự Yêu cầu trên Khay Máy con Gốc):** **ĐÃ TRIỂN KHAI, TỰ ĐỘNG + BUILD RC ARM64 TRONG VENV SẠCH PASS, & ĐÃ ĐẨY LÊN `origin/feature/setup-onboarding`** (2026-12-29; giữ nguyên Đóng băng UI/Tính năng; `MMT-Report` không thay đổi; các VM demo trực tiếp được giữ nguyên vẹn).
  - **Các bản sửa đã triển khai (`agent/dns_settings.py`, `agent/service_cli.py`, `agent/maintenance_gui.py`, `agent/setup_wizard.py`, `agent/child_tray.py`, `backend/server_entry.py`, `backend/scripts/server_preflight.py`, `requirements/backend.{in,txt}`, `packaging/{windows-server.spec,build-server-windows.ps1,update-windows.ps1,install-windows.ps1,installer-agent.iss,CaiDat_MayCon.bat}`, `KhoiDong_ChaMe.bat`):**
    1. **`P5-P1-02` (Khôi phục DNS/DoH khi gỡ cài đặt):** Thêm `JsonFileDnsJournal` (`tmp` nguyên tử + `fsync` + `os.replace`) và `MirroredDnsJournal` phản chiếu `dns_settings` từ SQLite LocalSystem sang tệp không bí mật `%ProgramData%\OGK-Agent\dns-settings-journal.json` (nối trong `agent/service_cli.py` cho cả dịch vụ đang chạy lẫn khôi phục wipe-tombstone). Nâng cấp `agent/maintenance_gui.py` để khôi phục chính xác DHCP/IPv4/IPv6 tĩnh trước khi cài Agent + Chrome/Edge DoH kể cả khi dịch chuyển `InterfaceIndex`, lùi an toàn về đặt lại loopback (`127.0.0.1`/`::1`) khi có `service.json` mà không có nhật ký (không bao giờ chạm card mạng không liên quan của máy chủ với `data_dir` cô lập/chưa cấu hình), bảo toàn nhật ký/dữ liệu khi khôi phục lỗi (`exit 2`), và hiện hộp thoại lỗi rõ ràng thay vì báo thành công âm thầm.
    2. **`P5-P1-05` (Build sạch Windows & phụ thuộc):** Ghim `pywin32==311; sys_platform == "win32"` trong `requirements/backend.{in,txt}` (cho `server_tray.py`); gỡ bỏ `'dns'` (`dnspython`) không dùng khỏi `packaging/windows-server.spec`; cập nhật `packaging/build-server-windows.ps1` chờ GUI `OGK-Server.exe --self-check --no-tk` qua `Start-Process -Wait -PassThru` và từ chối mọi tệp `*.db`/`secrets.json`/`*.pem`/`*.log` bên trong `dist\OGK-Server`; cô lập `MMT_DB_PATH` trong `--self-check` của `backend/server_entry.py` vào `TemporaryDirectory` tự dọn để self-check không bao giờ ghi `_internal\backend\app.db`, và mở rộng self-check để xác minh `vi-datetime.js` & `browser-extension/worker.js`.
    3. **`P5-P2-05` (Vòng đời Cài đặt, Nâng cấp & Gỡ cài đặt):** Thêm `resolve_active_agent_exe()` (giới hạn chặt trong `protected_root`) xuyên suốt `setup_wizard.py`, `maintenance_gui.py` và `CaiDat_MayCon.bat`; cập nhật `install_and_start_windows_service()` xử lý gọn dịch vụ `OGKAgentService` sẵn có và `ERROR_SERVICE_EXISTS` (`1073`) qua `stop` + `--startup auto update`; cập nhật `robocopy /MIR` của `update-windows.ps1` với `/XF 'unins*.exe' 'unins*.dat' 'active-release.txt' /XD 'scripts' 'releases'` và làm mới con trỏ `active-release.txt`; thêm `Sync-StartMenuShortcuts` vào `install-windows.ps1`; thêm cảnh báo mã thoát khác 0 trong `CaiDat_MayCon.bat` & `installer-agent.iss`; cập nhật `KhoiDong_ChaMe.bat` lên Python 3.13; và sửa phát hiện xung đột cổng TCP Windows (`connect_ex` + `SO_EXCLUSIVEADDRUSE`) trong `server_preflight.py`.
    4. **Thứ tự Khay Máy con Gốc (`agent/child_tray.py`):** Thay `reversed(rows)` bằng `_format_request_transparency_rows()` sắp xếp mới nhất trước thống nhất với Web Phụ huynh & Web Con.
    5. **`P5-P1-06` & sẵn sàng M1–M6 Giai đoạn 5B:** Đồng bộ `README.md`, `PRIVACY.md` (lưu trữ chính xác `chrome.storage.local[v1Session]`, `v1_activity_metadata`, `v1_request_contexts`, `v1_device_app_inventory`, `quarantine`, `dns-settings-journal.json`), `docs/lifecycle-and-release.md`, và `docs/windows-amd64-handoff.md` (danh sách kiểm tra đầy đủ M1–M6 trên Windows 10/11 x64 gốc Giai đoạn 5B).
  - **Xác minh & Tạo phẩm RC ARM64 Build trong Venv Sạch (`WIN-PVDT5LE5C5D:C:\Temp\ogk-p5a4-rc-artifacts\`, rõ ràng là RC kiểm thử khói `arm64` — KHÔNG phải `AMD64` gốc):**
    - Build trong **hai môi trường ảo Python 3.13.17 hoàn toàn mới, tách biệt** (`venv-agent` & `venv-server`); cả 6 kiểm tra PowerShell AST `packaging/*.ps1` đạt `0` lỗi; `FORBIDDEN_FILES_IN_DIST=0`; `OGK-Agent.exe self-check --no-tk` mã thoát `0`; `OGK-Server.exe --self-check --no-tk` mã thoát `0` (`frozen: true`, `modules_loaded: 24`, `argon2: ok`, `psl: ok`); `vi-datetime.js` (`c2e3c74c...`) & `worker.js` (`541e3c8f...`) đóng gói kèm khớp SHA-256 từng byte ở cả hai gói; `OGK-Server\packages\` chứa đủ `OGK-Agent-Setup-arm64.exe` & `OGK-Agent-Windows.zip`.
    - Tạo phẩm RC (trên `WIN-PVDT5LE5C5D`, `C:\Temp\ogk-p5a4-rc-artifacts\`):
      - `OGK-Agent.exe` (`arm64`, `8,992,961` B, SHA-256 `86a1b77906088e6575a19bb4d8f98882dea5ed4a412c416b0a72c187ebc73f62`)
      - `OGK-Agent-Windows.zip` (`arm64`, `27,541,709` B, SHA-256 `7d258a94667f6d9a640169a8384941601dfea2226c2059a496020e5217816fd9`)
      - `OGK-Agent-Setup-arm64.exe` (`arm64`, `23,533,691` B, SHA-256 `49eb919bc07881233e299ef38774a7245810da5790253d98fa50779608942966`)
      - `OGK-Server.exe` (`arm64`, `12,050,323` B, SHA-256 `f67de0caa7da9c88a4a87a13e6089f1f11fb3f3364d491774493d33729a31ffe`)
      - `OGK-Server-Windows-arm64.zip` (`arm64`, `81,278,748` B, SHA-256 `573a7999d605261a94b3187401f0046b04c08466f0821327b36d150f48b5da38`)
      - `OGK-Server-Setup-arm64.exe` (`arm64`, `76,952,635` B, SHA-256 `15a8e05234747d7053307dabf174fadd07ca251469a24505978ed8df938c6d3f`)
      - `OGK-Browser-Extension.zip` (MV3 độc lập kiến trúc, `37,919` B, SHA-256 `a4b725ad5bdb33262daa24a390ac056c0675fcef77a4a6a48fa7104cbbd5fbac`)
    - Kiểm thử tự động: macOS Python **577 passed, 0 failed, 1 skipped** (`568` sandbox + `9` loopback/TLS/DNS ngoài sandbox; `10/10` bài mới `test_phase5a_step4_lifecycle.py`), macOS Node + Chrome **56/56 passed**, `pip check` & `design-system --check` (`17/17`) PASS; Windows 11 ARM64 Python **170/170 passed** (Bước 1–4 + đóng gói + thiết lập + DNS + vòng đời), Windows Node + Edge thực **56/56 passed**; bản demo trực tiếp `WIN-OGK-SERVER` (`PID 8428`/`12432`, HTTPS `200`) và `OGKAgentService` (`PID 4332`, `Ethernet` `{127.0.0.1}`/`{::1}`) giữ nguyên vẹn.
  - **Cổng Còn Mở:** Build sạch Windows 10/11 `AMD64` gốc + nghiệm thu M1–M6 (`F-P0-05`, Giai đoạn 5B) vẫn **OPEN**. Sẵn sàng cho Giai đoạn 5B GO!
- **F-P0-05:** Cổng phát hành Windows 10/11 AMD64 gốc vẫn OPEN. Xác minh trên ARM64 UTM và trình duyệt headless không thể đóng cổng này.
- Lỗi build Inno Setup `READYLABEL1` trước đây đã được sửa trong `2dc6706` bằng `WizardForm.ReadyLabel.Caption`; không coi đó là lỗi kiểm thử thủ công mới mở nếu không có bằng chứng mới.
- Lỗi `test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` trước đây được báo cáo ngoài phạm vi Giai đoạn 8B.1. Kiểm tra trạng thái của nó trong đợt xác minh hồi quy thích hợp; không phân loại nhầm là lỗi kiểm thử thủ công mới xác nhận hay giả định nó vẫn đang lỗi.
- Các phát hiện cố ý giữ nguyên mã định danh ban đầu. Không có MT-07 trong báo cáo được cung cấp; không tự tạo ra mã này.

### 0.2 Khôi phục ngữ cảnh tối thiểu

Đọc các hướng dẫn kho mã trước khi chỉnh sửa:

1. `AGENTS.md` — các hướng dẫn áp dụng cho agent.
2. `SPEC.md` — hành vi hệ thống bắt buộc và phạm vi nộp bài.
3. `PROGRESS.md` — trạng thái dự án và các cổng chưa giải quyết.
4. `docs/onboarding-overhaul.md` — ưu tiên bằng chứng Giai đoạn 8B.2 mới nhất, cổng AMD64 gốc (Phần 8) và danh sách kiểm tra xác minh tương tác.

Đọc các tài liệu khác theo nhu cầu, tùy vấn đề hiện tại:

- `agent/SERVICE.md`, `agent/ENFORCEMENT.md`, `agent/DNS.md`
- `docs/offline-and-timing.md`, `docs/v1-dashboards-and-reports.md`, `docs/extension-navigation-blocking.md`
- `docs/auth-and-trust.md`, `docs/lifecycle-and-release.md`
- `docs/windows-acceptance.md`, `docs/windows-amd64-handoff.md`, `docs/windows-development.md`
- `DESIGN.md`, `PRIVACY.md`, `AUDIT.md`, `README.md`, và các hợp đồng dùng chung liên quan.

Không thực hiện thêm một cuộc kiểm toán toàn diện khác, không đọc mọi tài liệu lịch sử ngay từ đầu và không tạo lộ trình thứ hai. Chỉ khôi phục ngữ cảnh tối thiểu cần thiết cho giai đoạn hiện tại, sử dụng tìm kiếm và kiểm thử có mục tiêu, và giữ báo cáo ngắn gọn. Coi các tham chiếu commit cũ hơn trong tài liệu lịch sử là thông tin lịch sử, không phải đường cơ sở bàn giao. Kiểm tra mã nguồn và bằng chứng thực tế khi tài liệu đã cũ.

### 0.3 Quy trình Git và làm việc nhóm

- Kéo nhánh dùng chung về, xác nhận đường cơ sở bàn giao nằm trong lịch sử tổ tiên của nó và kiểm tra cây làm việc trước khi tạo nhánh riêng (gợi ý: `fix/post-manual-acceptance`).
- Nếu remote có các commit mới hơn, kiểm tra khác biệt và phối hợp với nhóm; không reset hoặc ghi đè chúng.
- Giữ mỗi bản sửa liên quan hợp lý trong một commit riêng biệt. Không force-push, không hợp nhất vào `main` và không ghi đè thay đổi của đồng đội mà chưa phối hợp.
- Cập nhật tài liệu bàn giao này và các tài liệu liên quan hiện có bằng kết quả thực tế cùng mã commit. Tái sử dụng các bản ghi tiến độ và nghiệm thu hiện có thay vì tạo báo cáo trùng lặp.
- Bắt đầu với **CHỈ Giai đoạn 1**. Chỉ chuyển sang các giai đoạn sau khi giai đoạn trước đã hoàn tất xác minh bắt buộc và được đồng đội/lập trình viên chấp thuận tiếp tục. Nếu không có môi trường Windows hoặc bằng chứng cần thiết, hãy báo cáo điểm chặn và cung cấp các bước xác minh thủ công cụ thể thay vì tuyên bố PASS.

## Báo cáo khắc phục sau nghiệm thu thủ công

Lập trình viên trước đã hoàn thành một phiên kiểm thử nghiệm thu thủ công chuyên sâu trên hai máy ảo Windows ARM64 UTM sử dụng bản build đã xác minh từ commit `2dc6706`. Phần lớn chức năng cốt lõi hoạt động trong phiên đó. Báo cáo phát hiện một lỗi chặn phát hành nghiêm trọng, một số vấn đề về độ tin cậy và báo cáo, cùng nhiều vấn đề UX.

Các phần sau bảo toàn nguyên vẹn hướng dẫn khắc phục ban đầu, triệu chứng quan sát được, tiêu chí nghiệm thu, các mục loại trừ và thứ tự giai đoạn. Hãy điều tra và khắc phục các phát hiện này mà không gây suy thoái hoặc làm suy yếu kiến trúc bảo mật hiện có.

## 1. Nguyên tắc làm việc

Trước khi thay đổi mã nguồn:

- Kiểm tra nhánh hiện tại, cây làm việc, các commit gần đây, kiến trúc liên quan, các bài kiểm thử hiện có và tài liệu khắc phục theo phương pháp khôi phục ngữ cảnh có mục tiêu ở Phần 0.
- Xác minh rằng các tạo phẩm được kiểm thử khớp với phiên bản mã nguồn được báo cáo.
- Tích hợp các phát hiện này vào trình theo dõi khắc phục hoặc tài liệu thiết lập hiện có. Không tạo thêm tài liệu Markdown trùng lặp không cần thiết.
- Coi các phát hiện bên dưới là hành vi quan sát được, không phải nguyên nhân gốc đã xác nhận.
- Tái lập sự cố và lần theo đường thực thi thực tế trước khi triển khai bản sửa.
- Không tái cấu trúc diện rộng ngoài phạm vi các phát hiện.
- Bảo toàn các đảm bảo bảo mật, ranh giới quyền riêng tư, xác minh mật mã, ngữ nghĩa chính sách và nhận diện hình ảnh người dùng hiện có.
- Bổ sung kiểm thử hồi quy cho mọi bản sửa chức năng.
- Tạo các commit nhỏ, có thể xác minh độc lập.
- Không reset, cài lại, hủy ghép đôi hoặc xóa dữ liệu VM hiện có trước khi thu thập bằng chứng chẩn đoán liên quan.
- Không đánh dấu một sự cố là đã giải quyết chỉ vì kiểm thử đơn vị (unit test) đạt.

Đối với các thay đổi UX:

- Thiết kế cho phụ huynh và trẻ em thông thường, không phải lập trình viên hay quản trị hệ thống.
- Giữ sự phức tạp kỹ thuật ẩn sau giao diện bất cứ khi nào có thể.
- Bảo toàn hệ thống thiết kế, thuật ngữ, màu sắc và tính nhất quán thành phần hiện có trên Web Phụ huynh, Web Con, hộp thoại Windows, Khay hệ thống (Tray Companion) và Tiện ích Trình duyệt.
- Tránh thay đổi không cần thiết đối với bố cục hiện có.
- Phân biệt rõ điều khiển bắt buộc với điều khiển kỹ thuật nâng cao.
- Không chỉ viết thêm tài liệu cho một quy trình đáng lẽ phải được đơn giản hóa bằng triển khai kỹ thuật.

## 2. Môi trường kiểm thử

VM Phụ huynh:

- Tên máy: `WIN-OGK-SERVER`
- IPv4: `192.168.64.3`
- Windows ARM64
- Cổng OGK Server: `8008`

VM Máy con:

- Tên máy: `WIN-PVDT5LE5C5D`
- IPv4: `192.168.64.2`
- Windows ARM64
- Tài khoản quản trị viên hiện có: `khanh` (cần xác minh)
- Tài khoản người dùng chuẩn mới tạo: `OGKChild`

Phiên bản tạo phẩm đã kiểm thử: `2dc6706`. Đây là các VM kiểm thử của lập trình viên ban đầu, không đảm bảo sẵn có cho thành viên khác. Nếu không có sẵn, hãy sử dụng môi trường và tài khoản kiểm thử Windows cô lập tương đương, ghi lại môi trường thực tế và phối hợp các phần xác minh bắt buộc còn lại. Không coi tên máy, địa chỉ IP hoặc cổng được liệt kê là mặc định chung.

Đợt dọn dẹp trước đã bảo toàn các bản sao lưu tại `C:\Temp\ogk-clean-backup-20261228\`.

## 3. P0 — MT-09: Dịch vụ Agent dừng khi chuyển đổi tài khoản Windows

### Hành vi quan sát được

Đây là lỗi chặn phát hành có mức ưu tiên cao nhất.

Agent hoạt động bình thường trong suốt quá trình kiểm thử mở rộng dưới tài khoản quản trị viên ban đầu.

Sau đó, một tài khoản Người dùng Chuẩn (Standard User) riêng biệt là `OGKChild` được tạo để mô phỏng triển khai thực tế.

Sau khi chuyển sang tài khoản này, Agent không thấy xuất hiện.

PowerShell xác nhận:

```
Name      : OGKAgentService
State     : Stopped
StartMode : Auto
StartName : LocalSystem
ExitCode  : 0
```

Chuyển lại tài khoản quản trị viên không khôi phục dịch vụ.

Dịch vụ được khởi động lại thủ công dưới tài khoản quản trị viên. Sau khi chuyển sang tài khoản Người dùng Chuẩn lần nữa, dịch vụ lại dừng.

Truy vấn Windows System Event Log trả về sự kiện 7045, xác nhận dịch vụ đã được cài dưới dạng dịch vụ LocalSystem tự động khởi động. Điều này không xác định nguyên nhân khiến dịch vụ dừng sau đó.

### Hành vi kỳ vọng

Dịch vụ Agent phải duy trì hoạt động độc lập với các phiên người dùng Windows tương tác.

Cài đặt OGK dưới tài khoản quản trị viên phải bảo vệ được tài khoản người dùng chuẩn mục tiêu mà không cần cài thêm Agent hay cấp quyền quản trị cho trẻ.

### Yêu cầu điều tra

Kiểm tra và gắn công cụ chẩn đoán khi cần thiết đối với:

- Điểm vào và vòng đời của Windows Service.
- Các nhánh tắt và dừng dịch vụ.
- Thông báo thay đổi phiên Windows.
- Chuyển đổi người dùng nhanh (Fast User Switching).
- Xử lý đăng nhập, đăng xuất, ngắt kết nối, kết nối lại, khóa và mở khóa.
- Lựa chọn phiên console đang hoạt động.
- Khởi tạo và chấm dứt Tray Companion.
- Giám sát tiến trình con.
- Vòng đời IPC và tài nguyên IPC theo từng phiên.
- Ngoại lệ phát sinh khi đổi hồ sơ người dùng.
- Các tài nguyên phụ thuộc sai vào môi trường hoặc hồ sơ của tài khoản cài đặt.
- Cấu hình khôi phục dịch vụ (Service recovery).
- Xung đột tiến trình trùng lặp hoặc khóa đơn thực thể tiềm ẩn.
- Thực thi chính sách và tính thời lượng sử dụng qua nhiều phiên người dùng.

Xác định liệu dịch vụ đang cố ý dừng, thoát âm thầm, bị sập hay bị thành phần khác dừng lại.

Thu thập bằng chứng từ Windows Event Logs, nhật ký OGK, trạng thái dịch vụ, trạng thái tiến trình và trước/sau các lần chuyển phiên.

### Yêu cầu khắc phục

- Tách biệt vòng đời Windows Service khỏi vòng đời Tray Companion.
- Đảm bảo thay đổi phiên tương tác không thể làm chấm dứt dịch vụ lõi.
- Đảm bảo ứng dụng khay phía trẻ khởi chạy đúng trong phiên tương tác mục tiêu.
- Không cấp đặc quyền nâng cao cho ứng dụng khay phía trẻ.
- Duy trì ACL hệ thống tệp, phân quyền IPC và trạng thái cấp máy được bảo vệ hiện có.
- Đảm bảo cơ chế thực thi vẫn hoạt động trong quá trình chuyển phiên.
- Đảm bảo việc tính thời lượng sử dụng không bị đặt lại hay đếm trùng do nhiều phiên.
- Cấu hình khôi phục phù hợp cho các lỗi dịch vụ ngoài dự kiến, đồng thời khắc phục tận gốc nguyên nhân.
- Bảo toàn các luồng gỡ cài đặt và bảo trì hợp lệ có phân quyền.
- Giữ mọi hoạt động giám sát minh bạch và nằm trong mô hình quyền riêng tư hiện có.

KHÔNG giải quyết bằng cách biến trẻ thành quản trị viên, cài dịch vụ riêng cho từng người dùng, tắt kiểm tra bảo mật hoặc chỉ thêm vòng lặp tự khởi động lại để che giấu lỗi gốc.

### Tiêu chí nghiệm thu Windows gốc

Xác minh bằng tài khoản quản trị viên và `OGKChild` thực tế:

1. Dịch vụ khởi động sau khi cài đặt hoặc khởi động có phân quyền.
2. Dịch vụ vẫn chạy khi chuyển từ Quản trị viên sang Người dùng Chuẩn.
3. Dịch vụ vẫn chạy khi chuyển ngược lại.
4. Dịch vụ trụ vững qua nhiều lần chuyển tài khoản lặp lại.
5. Dịch vụ trụ vững qua đăng xuất và đăng nhập thông thường.
6. Dịch vụ trụ vững qua khởi động lại Windows.
7. Companion xuất hiện đúng trong phiên của trẻ.
8. Chặn trang web vẫn hoạt động.
9. Chặn ứng dụng vẫn hoạt động.
10. Thực thi giới hạn thời gian và lịch trình vẫn hoạt động.
11. Trạng thái sử dụng và chính sách còn nguyên vẹn.
12. Telemetry tiếp tục đồng bộ.
13. Người dùng Chuẩn không thể dừng, gỡ cài đặt hoặc sửa đổi Agent được bảo vệ khi không có quyền.
14. Bảo trì có phân quyền của quản trị viên vẫn hoạt động.

Ghi lại bằng chứng cho từng kết quả.

#### Trạng thái Khắc phục & Xác minh Giai đoạn 1 (MT-09 — 2026-12-28, Commit `4c90f36`)

- **Trạng thái:** **VERIFIED PASS trên Windows ARM64 (`WIN-PVDT5LE5C5D`)** — toàn bộ 14 tiêu chí nghiệm thu đạt trong xác minh tương tác trực tiếp với Quản trị viên (`khanh`) + Người dùng Chuẩn (`OGKChild`), được xác nhận bởi Windows Event Logs sau kiểm thử (`0` lỗi Application/SCM kể từ `15:45`) và `C:\ProgramData\OGK-Agent\startup-diagnostics.log` (`5` lần chuyển `session_changed` sạch sẽ + khôi phục đầy đủ sau khởi động lại với `0` `WinError 10048` / `SystemExit: 3`). **Xác minh Windows 10/11 `AMD64` gốc (`F-P0-05`) vẫn OPEN.**
- **Nguyên nhân Gốc Đã Xác nhận (Bằng chứng Điều tra từ `WIN-PVDT5LE5C5D`):**
  - Application Event Log (`Event ID 255` lúc `11:40:17 AM` và `11:48:49 AM`) và `C:\ProgramData\OGK-Agent\startup-diagnostics.log` (`PID 3272` lúc `04:40:16Z`, `PID 13712` lúc `04:48:49Z`) chứng minh cả hai lần dừng đều lỗi do `OSError: [WinError 10048] error while attempting to bind on address ('127.0.0.1', 8765)` → Uvicorn `SystemExit: 3` → `OGKAgentService.SvcDoRun()` thoát sạch (`State: Stopped, ExitCode: 0`).
  - Trong `agent/service_runtime.py`, `AgentService.run()` đặt `server.serve()` vào `tasks` và trong `finally:` đặt `server.should_exit = True` rồi gọi ngay `task.cancel()`. Vì `uvicorn.Server._serve()` không có khối `try/finally` bao quanh `await self.main_loop()`, việc hủy `server_task` bỏ qua `server.shutdown()`, làm rò rỉ socket đang lắng nghe `127.0.0.1:8765` bên trong `OGKAgentService`. Khi `agent/service_cli.py` bắt `SessionChanged` và khởi chạy `AgentService` kế tiếp cho `OGKChild` (Session 2), Uvicorn không gắn lại được `127.0.0.1:8765` và gọi `sys.exit(3)`.
- **Bản Sửa Đã Triển khai (`4c90f36`: `agent/service_runtime.py`, `agent/service_platform.py`, `agent/service_cli.py`):**
  - Tách `server_task` khỏi `worker_tasks`, đặt `timeout_graceful_shutdown=2` và `install_signal_handlers = lambda: None`, và thêm `AgentService._shutdown_ipc_server()` để tắt Uvicorn êm đẹp (`should_exit = True`, chờ có giới hạn, chủ động `srv.close()` + `wait_closed()`) sao cho `127.0.0.1:8765` luôn được giải phóng trước khi trả về.
  - Kiểm tra `session_check()` trong `wait_companion_visible` và khi có lỗi runtime để các tranh chấp dọn dẹp lúc đổi phiên được phân loại là `SessionChanged`, trong khi mất hiển thị trong cùng phiên vẫn dừng dịch vụ theo NT1 (giữ nguyên `FAILURE_ACTIONS_ON_NONCRASH_FAILURES: FALSE`).
  - Thêm `session_shell_ready(session_id)` (`explorer.exe` hiện diện trong phiên Windows mục tiêu) vào `wait_active_session` và khôi phục `SessionChanged` giữa chừng xung quanh `launch_companion()`.
- **Xác minh Tự động & Bản Build:**
  - Toàn bộ `pytest` trên macOS: **509 passed, 0 failed, 1 skipped** (bỏ qua `pwsh` macOS), gồm 4 kiểm thử MT-09 mới (`test_mt09_*` trong `backend/tests/test_agent_service.py`).
  - Hệ thống thiết kế & unit test Node: `generate.py --check` (`17/17`), `pip check` sạch, bộ unit `node --test` **38/38 passed**.
  - VM Máy con Windows ARM64 (`WIN-PVDT5LE5C5D`, Python `3.13.17` Winsock thực): **5/5 kiểm thử MT-09 & hiển thị có mục tiêu PASSED**.
  - Bản build khói ARM64 (`OGK-Agent.exe` SHA-256 `4e6f54424c7dd332d3a3afa1ed5a94b7e90f740f6cb16d9c54c2c55daaca9742`, `OGK-Agent-Setup-arm64.exe` SHA-256 `7a9f0f5cdeb2f341275855706a9d0d022a9861861cde5b4b9d671fcab712e182`), nâng cấp tại chỗ qua `install-windows.ps1 -Mode Update -SkipWizard` bảo toàn `C:\ProgramData\OGK-Agent`.
- **Ma trận Nghiệm thu 14 Tiêu chí MT-09 (`WIN-PVDT5LE5C5D`, ARM64 — `AMD64` Gốc Đang Chờ `F-P0-05`):**

| # | Tiêu chí | Kết quả ARM64 | Bằng chứng |
|---|---|---|---|
| 1 | Dịch vụ khởi động sau khi cài đặt/khởi động có phân quyền | **PASS** | Nâng cấp tại chỗ + `Start-Service OGKAgentService` → `Running`, `LocalSystem`, `Auto`, `failureflag=FALSE`; sau khởi động lại `PID 3316` `Running`. |
| 2 | Dịch vụ vẫn chạy khi chuyển Admin → Standard User | **PASS** | Chuyển thủ công `khanh` → `OGKChild` + `startup-diagnostics.log` ghi `session_changed` sạch (`09:05:30Z`, `09:06:22Z`, `09:13:24Z`, `09:17:21Z`), `0` lỗi Event Log. |
| 3 | Dịch vụ vẫn chạy khi chuyển ngược lại | **PASS** | Chuyển thủ công `OGKChild` → `khanh` xác nhận vẫn chạy với `--companion` (`PID 1484` `SessionId=2` `WIN-PVDT5LE5C5D\khanh`). |
| 4 | Trụ vững qua nhiều lần chuyển tài khoản lặp lại | **PASS** | Chuyển lặp lại `khanh` ↔ `OGKChild` hoàn tất với `0` `WinError 10048`, `0` lỗi Application/SCM Event Log. |
| 5 | Trụ vững qua đăng xuất và đăng nhập thông thường | **PASS** | Đã xác minh đăng xuất và đăng nhập thủ công; ghi nhận sạch `session_changed` → `dns_proxy_started`. |
| 6 | Trụ vững qua khởi động lại Windows | **PASS** | Khởi động lại Windows đầy đủ (`09:15:50Z`) rồi đăng nhập trực tiếp `OGKChild` (`09:16:38Z` `dns_proxy_started`); `OGKAgentService` `Running` (`PID 3316`). |
| 7 | Companion xuất hiện đúng trong phiên của trẻ | **PASS** | Xác minh trong khay desktop `OGKChild` (`PID 1252`, `SessionId=2`, Chủ sở hữu `WIN-PVDT5LE5C5D\OGKChild`, `session.json` đã nhận & xóa). |
| 8 | Chặn trang web vẫn hoạt động | **PASS** | Xác minh thủ công trong `OGKChild` trước và sau khởi động lại; DNS `Ethernet` `{127.0.0.1}` hoạt động (`dns_proxy_started` + `policy_version=15,16`). |
| 9 | Chặn ứng dụng vẫn hoạt động | **PASS** | Xác minh thủ công trong `OGKChild` trước và sau khởi động lại. |
| 10 | Thực thi thời gian & giới hạn lịch trình hoạt động | **PASS** | Xác minh thủ công trong `OGKChild` trước và sau khởi động lại. |
| 11 | Trạng thái sử dụng và chính sách còn nguyên vẹn | **PASS** | Thời lượng sử dụng được bảo toàn qua mọi lần chuyển phiên và khởi động lại (không đặt lại hay đếm trùng). |
| 12 | Telemetry tiếp tục đồng bộ | **PASS** | Xác nhận đồng bộ lên Bảng điều khiển Phụ huynh (`192.168.64.3:8008/parent/`) qua các lần chuyển phiên và sau khởi động lại. |
| 13 | Standard User không thể dừng, gỡ cài đặt hoặc sửa Agent | **PASS** | `OGKCHILD_IN_ADMINISTRATORS=False`; `OGKChild` bị từ chối dừng dịch vụ và truy cập `C:\ProgramData\OGK-Agent`; `C:\Program Files\OGK-Agent` chỉ có quyền `Users:(OI)(CI)(RX)`. |
| 14 | Bảo trì có phân quyền của quản trị viên vẫn hoạt động | **PASS** | Xác minh GUI Bảo trì của quản trị viên hoạt động bình thường dưới `khanh`. |

## 4. P1 — Danh sách tồn đọng về độ tin cậy và chức năng

Các vấn đề sau phải được theo dõi, nhưng không triển khai cho đến khi MT-09 được giải quyết, xác minh và Giai đoạn 2 được phê duyệt.

### MT-08: Tiện ích mở rộng không tự động kết nối lại

Quan sát thấy sau khi khởi động lại Windows và trước đó sau khi khởi động lại trình duyệt.

Tiện ích mở rộng yêu cầu kết nối lại thủ công từ cổng của con.

Kỳ vọng:

- Khôi phục trạng thái kết nối đã lưu hợp lệ sau khi khởi động lại trình duyệt hoặc Windows.
- Xử lý đúng các lần khởi động lại MV3 Service Worker.
- Tự động nối lại đồng bộ khi máy chủ có thể kết nối lại.
- Bảo toàn thực thi chính sách ngoại tuyến hợp lệ.
- Chỉ yêu cầu người dùng can thiệp khi quyền truy cập thực sự hết hạn, bị thu hồi hoặc không hợp lệ.
- Phân biệt rõ trạng thái bảo vệ trực tuyến, bảo vệ đệm ngoại tuyến, đang đồng bộ và đã ngắt kết nối.

Không làm suy yếu thời hạn token, cơ chế thu hồi, xác thực TLS hoặc giới hạn origin.

### MT-02: Lỗi Extension context invalidated

Trang lỗi của tiện ích trình duyệt báo:

```
Uncaught Error: Extension context invalidated
```

Dấu vết ngăn xếp trỏ tới `pulse.js`, khoảng dòng 4:

```
chrome.runtime.sendMessage({ type: "pulse" }).catch(() => {});
```

Điều tra cả ngoại lệ đồng bộ lẫn từ chối Promise.

Đảm bảo các content script cũ dừng bộ hẹn giờ khi ngữ cảnh Tiện ích không còn hợp lệ. Bảo toàn hành vi tối thiểu quyền riêng tư chỉ đo thời gian.

Kiểm thử tải lại tiện ích, cập nhật, tắt/bật, khởi động lại trình duyệt, các tab cũ và chuyển đổi vòng đời worker.

### MT-03: Lỗi vòng đời gỡ cài đặt

Trong lúc dọn dẹp, `install-windows.ps1 -Mode Uninstall` gọi gỡ cài đặt bảo trì không giao diện, thao tác này đã xóa `OGKAgentService`.

Sau đó kịch bản gọi `Stop-AgentServiceAndProcesses`, trong đó `WaitForStatus` thất bại vì dịch vụ không còn tồn tại.

Kịch bản thoát với mã 1.

Làm cho vòng đời gỡ cài đặt có tính lũy đẳng và bền vững trước dịch vụ đã dừng hoặc đã bị xóa.

Bảo toàn yêu cầu gỡ cài đặt có phân quyền và các đảm bảo dọn dẹp hiện có.

### MT-01: Tải xuống trình cài đặt Agent thất bại chập chờn

Edge thi thoảng báo:

```
Couldn't download — Network issue
```

Cùng trình cài đặt ARM64 đó sau đó tải thành công, và mã SHA-256 khớp với tạo phẩm đã xác minh.

Điều tra cách máy chủ xử lý tải xuống, ngắt kết nối, header phản hồi, content length, truyền dòng (streaming) và hành vi timeout liên quan.

Phân biệt lỗi tải xuống mạng với cảnh báo uy tín Microsoft SmartScreen.

Không bỏ qua SmartScreen, không tắt bảo mật trình duyệt và không bỏ qua xác thực chứng chỉ như một giải pháp lâu dài.

#### Trạng thái Khắc phục & Xác minh Giai đoạn 2 (`MT-02`, `MT-08`, `MT-03`, `MT-01` — 2026-12-28)

- **Trạng thái:**
  - **`MT-02` & `MT-08`:** **VERIFIED PASS trên Windows ARM64 (`WIN-PVDT5LE5C5D`)** trong các kịch bản tương tác Edge/khởi động lại/ngoại tuyến/kết nối lại đã kiểm thử, cộng thêm tự động PASS trên macOS & Windows ARM64.
  - **`MT-01` & `MT-03`:** **Đã triển khai & tự động PASS** trên macOS & Windows ARM64; nghiệm thu tương tác (tải LAN từ `OGK-Server.exe` build lại và chạy `-Mode Uninstall` thực tế) vẫn **PENDING** cho đến đợt xác minh cài đặt/gỡ cài đặt tích hợp cuối cùng ở Giai đoạn 5.
  - **Windows 10/11 `AMD64` gốc (`F-P0-05`):** Vẫn **OPEN**.
- **Các Commit trên `feature/setup-onboarding`:**
  - `4e502ad` (`MT-02`): `browser-extension/pulse.js`, `browser-extension/tests/v1.test.cjs`
  - `668b431` (`MT-08`): `browser-extension/worker.js`, `browser-extension/connect.js`, `child-app/extension-connect.js`, `docs/extension-navigation-blocking.md`, `browser-extension/tests/v1.test.cjs`
  - `9f2d5c5` (`MT-03`): `packaging/install-windows.ps1`, `backend/tests/test_phase4_packaging.py`
  - `47f9554` (`MT-01`): `backend/app/kids_app.py`, `backend/app/services/binding.py`, `backend/tests/test_phase4_packaging.py`
  - `b2ba217` (bổ sung Giai đoạn 2): `packaging/install-windows.ps1` (gỡ bọc `MethodInvocationException` của PS 5.1 quanh `WaitForStatus`), `backend/serve.py` (giữ bất biến `timeout_keep_alive=15`), `backend/tests/test_phase4_packaging.py`
- **Nguyên nhân Gốc & Bản Sửa Đã Triển khai:**
  - **`MT-02` (Vô hiệu hóa ngữ cảnh `pulse.js`):** Trong MV3 content script, `chrome.runtime.sendMessage({ type: "pulse" })` ném ngoại lệ đồng bộ `Error: Extension context invalidated` sau khi tải lại/tắt/cập nhật tiện ích trước khi kịp trả về Promise, và `pulse.js` chưa bao giờ xóa `setInterval` của nó. Đã bọc `sendMessage` bằng `try/catch` đồng bộ + `.catch()` bất đồng bộ, kiểm tra `("id" in runtime && !runtime.id)`, và gọi `clearInterval(timerId)` khi ngữ cảnh bị vô hiệu hóa trong khi vẫn bảo toàn bất biến quyền riêng tư chỉ dùng `document.hidden` (`test_extension_pulse_remains_visibility_only`).
  - **`MT-08` (Tự động kết nối lại của Tiện ích qua khởi động lại trình duyệt/Windows):** Trước đây `worker.js` chỉ lưu chứng thực v1 trong `chrome.storage.session` tạm thời, buộc kết nối lại thủ công từ `/child/` sau mỗi lần đóng Edge hoặc khởi động lại Windows. Với sự đồng ý của người dùng, `child-app/extension-connect.js` và `browser-extension/connect.js` truyền `expires_in` sang `worker.js`, nơi chỉ lưu bền vững `v1Session` phạm vi hẹp 12 giờ (`{ protocol, origin, token, device_id, token_expires_at, policy, policyHash, lastSyncAt }`) trong `chrome.storage.local` riêng tư của tiện ích (không bao giờ lưu refresh token của agent, chứng thực thiết bị, mã PIN hay token IPC `127.0.0.1:8765`; `/child/` dùng 0 `window.localStorage`). Khi `onStartup` lạnh / MV3 worker thức dậy, `loadActiveV1Tracking()` + `restoreAndSyncV1()` xác thực `origin === trustedOrigin`/`managedOrigin`, `policy.expires_at` (mở an toàn 7 ngày), và `token_expires_at`, khôi phục `offline_cached` (`OFFL`) + quy tắc DNR đệm nếu máy chủ tạm không liên lạc được, tự nâng cấp lên `connected` (`ON`) ngay khi máy chủ sẵn sàng, và xóa sạch `v1Session` + quy tắc DNR ngay khi gặp HTTP `401` hoặc `reset-trusted-origin`.
  - **Ranh giới Bảo mật Có chủ đích so với Hạn chế Còn lại (Hạn Token 12 Giờ của `MT-08`):** Token tiện ích được lưu có **thời hạn 12 giờ** có chủ đích (máy chủ cấp qua `/api/v1/auth/extension-credential`, chỉ giới hạn cho đồng bộ chính sách tiện ích và telemetry, không lưu refresh token âm thầm trên trình duyệt). Trong khung 12 giờ, khởi động lại trình duyệt, tạm ngưng MV3 worker, khởi động lại Windows và gián đoạn máy chủ tạm thời đều tự động kết nối lại. Khi token 12 giờ hết hạn (hoặc bị thu hồi qua HTTP `401`), tiện ích cố ý xóa `v1Session`, chuyển về `disconnected` (`revoked_or_expired_token`) và yêu cầu xác thực lại từ `/child/` — đây là **ranh giới bảo mật có chủ đích** để giới hạn phạm vi lộ chứng thực trong hồ sơ trình duyệt người dùng chuẩn (trong khi thực thi DNS/ứng dụng/thời gian cấp máy của Agent vẫn tiếp tục không gián đoạn). Không triển khai đường gia hạn tự động dài hạn vì lưu chứng thực làm mới dài hạn trong hồ sơ trình duyệt mà trẻ truy cập được sẽ làm suy yếu mô hình bảo mật; kết nối lại một lần sau mỗi 12+ giờ là đánh đổi tiện dụng đã biết.
  - **`MT-03` (Tính lũy đẳng khi gỡ cài đặt):** Sau khi gỡ cài đặt bảo trì không giao diện xóa `OGKAgentService`, `Stop-AgentServiceAndProcesses` trong `packaging/install-windows.ps1` gọi `$svc.WaitForStatus(...)` lên dịch vụ đã xóa và ném `MethodInvocationException` bọc `InvalidOperationException` dưới Windows PowerShell 5.1, thoát với mã 1. Đã cập nhật `Stop-AgentServiceAndProcesses` để xử lý gọn dịch vụ đã dừng, không tồn tại hoặc đang chờ xóa (kiểm tra cả `$_.Exception` lẫn `$_.Exception.InnerException`) và chấp nhận các mã thoát `0, 1060, 1072` của `sc.exe delete`.
  - **`MT-01` (Tải xuống trình cài đặt `/kids/` chập chờn):** Thăm dò trực tiếp vào `WIN-OGK-SERVER` (`192.168.64.3:8008`) phát hiện `HEAD /kids/agent-setup.exe` trả về `405 Method Not Allowed` và các tuyến tải nhị phân băm tệp 25–29 MB đồng bộ trên đĩa (`compute_hash=True`), gây tăng vọt TTFB gấp 6 lần (`25 ms` → `157 ms`) dưới tải đồng thời (dù 10/10 lượt tải tuần tự & 4/4 lượt tải đồng thời đều hoàn tất với SHA-256 khớp `2b30233d2a4f13a8...`). Đã bật `methods=['GET', 'HEAD']` kèm `stat_result` trên các tuyến tải `/kids/` (bảo toàn `Cache-Control: no-store` và nối tải `206 Partial Content`), thêm `threading.Lock()` bảo vệ `_HASH_CACHE`, và truyền `compute_hash=False` ở các điểm cuối tải nhị phân.
- **Kết quả Xác minh (`b2ba217`):**
  - **Toàn bộ bộ macOS:** `pytest` **510 passed, 0 failed, 1 skipped** (bỏ qua `pwsh` macOS; 501 trong sandbox + 9 kiểm thử loopback socket); `node --test` **40/40 passed**; `design-system/generate.py --check` **17/17 PASS**; `pip check` sạch.
  - **Kiểm tra tự động trên VM Máy con Windows ARM64 (`WIN-PVDT5LE5C5D` / `ogk-utm`):** Kiểm tra cú pháp AST PowerShell 5.1 của `packaging/install-windows.ps1` (`PS51_AST_ERRORS=0`), kiểm thử bắt lỗi `WaitForStatus` dịch vụ đã xóa trực tiếp trên PS 5.1 **PASS**, `pytest` (`test_phase4_packaging.py`, `test_binding_flow.py`, `test_legacy_safety.py`) **59 passed, 0 failed**, `node --test` **40/40 passed, 0 failed**.
  - **Xác minh thủ công tương tác trên VM Máy con Windows ARM64 (dàn sẵn `C:\OGK-UX-Review\OGK-Browser-Extension-Phase2\`, ZIP SHA-256 `85ab0da8ac369b1aa65cdf6e79029f41af5c6b67829fc003f294a8d9c878df0f`):** **6/6 PASS**:
    1. `MT-02`: Tải lại tiện ích trong Edge không sinh thêm lỗi `Extension context invalidated`.
    2. `MT-08`: Tự động kết nối lại (`ON`) sau khi khởi động lại toàn bộ trình duyệt Edge.
    3. `MT-08`: Tự động kết nối lại (`ON`) sau khi khởi động lại toàn bộ Windows.
    4. `MT-08`: Thực thi chính sách đệm (`OFFL`) tiếp tục hoạt động khi OGK Server ngoại tuyến.
    5. `MT-08`: Tự động kết nối lại (`ON`) khi OGK Server khả dụng trở lại.
    6. Kiểm tra hồi quy: Chặn trang web vẫn hoạt động bình thường.
  - **Đang chờ Giai đoạn 5 / Xác minh Phát hành:** Chạy trực tiếp `-Mode Uninstall` trong đợt kiểm thử cài đặt/gỡ cài đặt sạch tích hợp (`MT-03`); triển khai `OGK-Server.exe` build lại có bản sửa `MT-01` (`47f9554`); nghiệm thu Windows `AMD64` gốc (`F-P0-05`).

## 5. P1 — Độ chính xác của báo cáo và thông báo

### MT-04: Số lượt chặn trang web bị thổi phồng

Số đếm quan sát được bao gồm:

- 304 lượt chặn trang web sau một vài lần thử thủ công.
- Sau đó, 349 lượt chặn cho `example.com`.
- 40 lượt chặn cho `wikipedia.org`.

Điều tra xem báo cáo có tổng hợp các truy vấn DNS thô, lần thử lại, tra cứu A/AAAA, kết nối suy đoán, lượt chặn điều hướng của tiện ích hay sự kiện telemetry trùng lặp hay không.

Yêu cầu:

- Phân biệt yêu cầu bị chặn ở tầng DNS với lượt chặn điều hướng trình duyệt đã xác nhận.
- Không biểu diễn truy vấn DNS thô như các lượt truy cập có chủ ý của trẻ.
- Tránh đếm trùng ngoài ý muốn giữa Agent và Tiện ích.
- Giữ lại các bộ đếm kỹ thuật chính xác ở nơi hữu ích.
- Sử dụng ngữ nghĩa tổng hợp và khử trùng lặp có tài liệu rõ ràng.
- Gắn nhãn chỉ số rõ ràng trên giao diện phụ huynh.
- Không đưa vào thu thập lịch sử duyệt web, kiểm tra nội dung trang, giám sát gõ phím hay hình thức theo dõi xâm lấn khác.

### MT-05: Thông báo chặn hiện sớm khi trình duyệt tự động gợi ý

Một popup chặn gốc của OGK xuất hiện trong khi Edge đang gợi ý `example.com` trên thanh địa chỉ, trước khi nhấn Enter.

Điều này phù hợp với cơ chế phân giải DNS suy đoán, dù cần xác minh đường thực thi chính xác.

Không tắt lớp bảo vệ DNS.

Thay vào đó:

- Tách biệt thực thi ở tầng mạng khỏi thông báo gây phiền nhiễu cho người dùng.
- Tránh các popup gây gián đoạn chỉ do DNS prefetch hoặc lưu lượng thử lại khi không thể xác lập hành vi điều hướng có chủ ý.
- Ưu tiên trang chặn của trình duyệt cho các lần điều hướng trình duyệt đã xác nhận khi Tiện ích khả dụng.
- Dùng thông báo dự phòng tổng hợp hợp lý, không xâm lấn cho chế độ bảo vệ chỉ-DNS.
- Tránh trùng lặp giữa popup gốc và trang chặn trình duyệt cho cùng một hành động.
- Bảo toàn bảo vệ khi Tiện ích trình duyệt bị tắt.

Không cố suy đoán ý định người dùng thông qua giám sát trình duyệt mang tính xâm lấn.

### MT-06: Báo cáo chặn ứng dụng bị chậm

PuTTY và bản sao đổi tên của nó đã bị chặn thành công, nhưng báo cáo phụ huynh ban đầu chỉ hiện Notepad.

Vài phút sau, báo cáo hiển thị:

- `test-app.exe`: 4 lượt chặn.
- `putty.exe`: 3 lượt chặn.
- `Notepad.exe`: 1 lượt chặn.

Đây là đồng bộ bị trễ, không phải xác nhận mất sự kiện.

Điều tra chu kỳ gom lô, lập lịch tải lên, hành vi làm mới báo cáo, bộ nhớ đệm máy chủ và độ tươi dữ liệu trên UI.

Hướng tới độ trễ báo cáo có giới hạn hợp lý, lý tưởng trong khoảng 10–30 giây khi trực tuyến nếu phù hợp với kiến trúc hiện có.

Bảo toàn hàng đợi ngoại tuyến, hành vi thử lại, mức sử dụng tài nguyên có giới hạn và khử trùng lặp.

Hiển thị thông tin thời điểm đồng bộ gần nhất có ý nghĩa ở nơi phù hợp.

#### Trạng thái Khắc phục & Xác minh Giai đoạn 3 (`MT-04`, `MT-05`, `MT-06`, `UX-04`, phần báo cáo `UX-08` — 2026-12-28)

- **Trạng thái:** **VERIFIED PASS trên Windows ARM64 (`WIN-OGK-SERVER` + `WIN-PVDT5LE5C5D` triển khai từ `1ca3caf`)** — toàn bộ 6 kiểm tra hai-VM tương tác (`MT-04`, `MT-05`, `MT-06`, `UX-04`, danh tính báo cáo `UX-08`, và kiểm tra nhanh hồi quy `MT-09`) đều đạt cùng với xác minh tự động đầy đủ trên macOS & Windows ARM64. **Windows 10/11 `AMD64` gốc (`F-P0-05`) và các kiểm tra cài đặt/gỡ cài đặt tích hợp cuối Giai đoạn 5 (`MT-01`, `MT-03`) vẫn OPEN.**
- **Các Commit trên `feature/setup-onboarding`:**
  - `705efee` (`MT-04`, `MT-05`): `shared/contracts/events.py`, `backend/app/core_models.py`, `backend/app/core_schemas.py`, `backend/app/routers/core.py`, `backend/app/services/core.py`, `backend/app/services/core_reports.py`, `backend/app/services/browser_timing.py`, `backend/app/services/lifecycle.py`, `backend/app/services/retention.py`, `browser-extension/worker.js`, `agent/dns_proxy.py`, `agent/service_runtime.py`, `agent/local_cache.py`, `parent-app/parent-views.js` + kiểm thử hồi quy
  - `8e8f880` (`MT-06`, `UX-04`): `agent/sync_engine.py`, `agent/service_runtime.py`, `agent/notice_manager.py`, `agent/child_tray.py`, `parent-app/script.js` + kiểm thử hồi quy
  - `fe4b3d9` (danh tính báo cáo `UX-08`): `agent/app_enforcer.py`, `agent/enforcement_worker.py`, `agent/service_runtime.py`, `backend/app/services/core_reports.py`, `backend/app/assets/v1-reports.js`, `parent-app/parent-views.js` + kiểm thử hồi quy
- **Nguyên nhân Gốc Đã Xác nhận & Bản Sửa Đã Triển khai:**
  - **`MT-04` (Thổi phồng số lượt chặn trang web):** `DNSProxy.emit('blocked_domain')` không có cơ chế gộp đợt theo tên miền (mỗi gói `A`/`AAAA`/`HTTPS`/`SVCB`/thử lại DNS của Windows đều chèn một hàng `v1_activity` riêng), trong khi tiện ích trình duyệt v1 chưa bao giờ báo cáo các lượt chặn điều hướng trình duyệt đã xác nhận, khiến `core_reports.py` cộng dồn nhiễu DNS thô thành "Trang web bị chặn". Đã sửa xuyên suốt các tầng trong khi giữ nguyên hợp đồng F3 `ActivityEvent` 7 trường khép kín: (1) thêm bảng bổ sung `v1_activity_metadata` (`source`, `app_sha256`, được xóa trong `lifecycle.py` và `retention.py`) và các trường phong bì tùy chọn khép kín `block_source` + `app_sha256` trên `DeliveredEvent`; (2) thêm điểm cuối chỉ gửi tên miền `POST /api/v1/extension/blocked-navigation` (khử trùng 15s phía máy chủ, 10s không chặn phía client trong `worker.js`); (3) thêm gộp đợt `blocked_domain` 30s theo `(registrable_domain, policy_id)` trong `DNSProxy` (vẫn luôn trả về `REFUSED` cho mọi truy vấn); (4) cập nhật `core_reports.py` để tách lượt chặn điều hướng trình duyệt đã xác nhận (`blocked_web_navigations`, `blocked_navigations_top`) khỏi các đợt DNS gộp 30s (`blocked_dns_requests`, `blocked_dns_top`) đồng thời giữ số đếm kỹ thuật `raw_blocked_dns_requests` và khử trùng liên tầng các đợt DNS nằm trong ±30s quanh một lượt chặn điều hướng trình duyệt đã xác nhận; (5) cập nhật `parent-app/parent-views.js` với nhãn tiếng Việt rõ ràng phân biệt điều hướng trình duyệt với yêu cầu tầng DNS.
  - **`MT-05` (Popup gốc hiện sớm khi tự động gợi ý thanh địa chỉ trình duyệt):** Hai nguyên nhân gốc: (1) `browser_timing.py` hết hạn `navigation_enforcing` sau 10 giây trong khi `chrome.alarms` của MV3 đánh thức mỗi 30 giây, nên khi Edge tạm ngưng MV3 worker trên `edge://newtab` (nơi `pulse.js` không chạy), `extension_notice_active()` trả về `False` và truy vấn DNS suy đoán của thanh địa chỉ bật lên thông báo nổi Tk; (2) các loại bản ghi prefetch chỉ siêu dữ liệu (`HTTPS`/`SVCB`) kích hoạt popup gốc ở chế độ dự phòng chỉ-DNS với thời gian hồi ngắn 5s. Đã sửa bằng cách: (1) tách `DOMAIN_TTL_SECONDS` 10s nghiêm ngặt khỏi `ENFORCING_TTL_SECONDS` 45s trong `browser_timing.py` (vẫn xóa ngay khi `navigation_enforcing=False`, hết hạn hoặc bị thu hồi) và làm mới trên `webNavigation.onBeforeNavigate`; (2) từ chối âm thầm `HTTPS`/`SVCB`/`TXT`/`SRV`/`CAA` mà không bật popup nổi (vẫn kiểm tra `tray.visible()` theo NT1); (3) tăng `notice_cooldown_seconds` dự phòng của `DNSProxy` sản xuất từ `5s` lên `30s`.
  - **`MT-06` (Báo cáo chặn ứng dụng bị trễ):** `SyncEngine.outbox_loop()` ngủ cố định 60s giữa các lượt tải lên mà không có sự kiện đánh thức khi gặp sự kiện quan trọng, cộng hưởng với chu kỳ thăm dò nền 15s của Bảng điều khiển Phụ huynh. Đã sửa bằng cách giảm `outbox_interval_seconds` xuống `15.0s`, thêm `SyncEngine.notify_outbox()` an toàn luồng với độ trễ chống dội `2.0s` (kích hoạt trên `blocked_app`, `blocked_domain`, `locked`, `quota_warning`, `override_granted`, `security`, `appeal` và khi kết nối lại, kèm lùi cấp số nhân có giới hạn tới 60s khi ngoại tuyến), giảm chu kỳ làm mới báo cáo nền của Bảng điều khiển Phụ huynh xuống `10s`, và cung cấp `last_synced_at` trong `core_reports.py` / `parent-views.js` (hướng tới độ trễ trực tuyến ~3–15s).
  - **`UX-04` (Mốc thời gian UTC trong lịch sử thông báo gốc):** `BlockNoticeManager._record_history()` định dạng trực tiếp `self.now_utc().strftime('%H:%M:%S')` theo UTC mà không đổi sang múi giờ gia đình/cục bộ, và `ChildTray` không bao giờ truyền `self.timezone` vào `BlockNoticeManager`. Đã sửa bằng cách lưu `ts_utc` chuẩn UTC trên các hàng lịch sử, chuyển `ts` hiển thị sang `ZoneInfo` của gia đình (mặc định múi giờ cục bộ OS nếu chưa đặt), nối `timezone_name=self.timezone` và `self.notices.set_timezone(...)` trong `ChildTray` khi cập nhật `/v1/tray/context`, và vẽ lại ngay cửa sổ lịch sử đang mở.
  - **`UX-08` (Chuẩn bị danh tính báo cáo cho ứng dụng bị đổi tên):** `AppEnforcer.scan()` vốn đã xác minh SHA-256 của từng tệp nhị phân (`ExecutableHashes.digest()`), nhưng lại bỏ đi trước khi phát `blocked_app` / `app_stop`. Đã sửa bằng cách gắn `app_sha256` đã xác minh vào phong bì `DeliveredEvent` (`app_activity_sink` trong `EnforcementWorker` / `AgentService` → `v1_activity_metadata.app_sha256`), nhóm các hàng `blocked_app` và `app_stop` có mã băm xác minh theo `sha256` trong `core_reports.py` (phân giải `subject` chuẩn từ `AppRule.process_name` trong chính sách, bảo toàn các bí danh `observed_subjects`, không bao giờ gộp các mã băm khác nhau hay hàng cũ không có mã băm), và hiển thị tên ứng dụng dễ nhận biết kèm tên tệp thực thi quan sát được trong `parent-app/parent-views.js` (phối hợp cho `UX-07` Giai đoạn 4).
- **Xác minh Tự động (`fe4b3d9`, macOS):**
  - Toàn bộ bộ `pytest`: **517 passed, 0 failed, 1 skipped** (bỏ qua `pwsh` macOS; `508` sandbox + `9` kiểm thử loopback socket), gồm các kiểm thử có mục tiêu mới cho `MT-04`, `MT-05`, `MT-06`, `UX-04`, và `UX-08`.
  - `node --test` (`frontend-tests/v1.test.cjs`, `browser-extension/tests/v1.test.cjs`, `browser-extension/tests/worker.test.cjs`): **42/42 passed, 0 failed**.
  - `design-system/generate.py --check`: **17/17 PASS**; `pip check`: sạch.
- **Lưu ý về Bài kiểm thử Múi giờ Ghi nhận Trước đó:** `backend/tests/test_v1_dashboards.py::test_reports_household_zone_and_dst_interval_split` đã đạt trong toàn bộ bộ 517 kiểm thử (`0` lỗi).
- **Bản Build & Triển khai Tích hợp Hai-VM Trung gian (`1ca3caf`, 2026-12-28 — Windows ARM64):**
  - **Các Tạo phẩm Đã Build & Xác minh (từ `git archive 1ca3caf` trên `WIN-PVDT5LE5C5D`, các bài self-check ngoại tuyến PASS):**
    - `OGK-Server.exe` (`14,720,290` B, SHA-256 `708b42eaf4304fd34e5e8def08e555e90815051ec6475140de4237319ec6ad9a`)
    - `OGK-Server-Setup-arm64.exe` (`83,555,236` B, SHA-256 `23d0f2439cfbfe1beef1d0d31800e21f4b6fcc4f529c029cfac4e1d9baf02818`)
    - `OGK-Agent.exe` (`10,765,341` B, SHA-256 `d0c17880d7fb8f4d1759f1928220a05d9a18d7a34a91b5ca75809085016c471d`)
    - `OGK-Agent-Setup-arm64.exe` (`25,292,075` B, SHA-256 `0cc3390a4d2ca714b28756d6b33ac0f2890aa34c5bef095420c643666b0f7527`)
    - `OGK-Browser-Extension-Phase3.zip` (`34,066` B, SHA-256 `1b6f293b4b0daf81357436c1f2b844d10e5f350b8729ba996ea3d5b1966fe0da`), giải nén tại `C:\OGK-UX-Review\OGK-Browser-Extension-Phase3\`
  - **Triển khai Tại chỗ Không Phá hủy & Di chuyển Lược đồ Bổ sung:**
    - Bản sao lưu giữ tại `WIN-OGK-SERVER:C:\Temp\ogk-phase3-backup-quiescent\` và `WIN-PVDT5LE5C5D:C:\Temp\ogk-agent-p3-backup\`.
    - Nâng cấp `WIN-OGK-SERVER` (`192.168.64.3`) tại chỗ qua `OGK-Server-Setup-arm64.exe /VERYSILENT /NORESTART` (`INSTALLER_EXIT=0`, đã xác minh SHA-256 sau cài) và khởi động lại ở Session 1. `--create-schema` tạo `v1_activity_metadata` (`34 → 35` bảng, các cột `delivery_id, source, app_sha256`) trong khi bảo toàn 100% dữ liệu hiện có (`v1_households=1`, `v1_accounts=2`, `v1_children=1`, `v1_devices=1`, `v1_policies=17`, `v1_activity=2469 → 2489+`, `v1_heartbeat_usage=1`, `v1_child_pins=1`, `v1_requests=2`). Toàn bộ `1,162` bản ghi `blocked_domain` thô lịch sử được bảo toàn nguyên vẹn và gộp thành `22` đợt DNS 30 giây (`wikipedia.org: 10`, `reddit.com: 6`, `example.com: 4`, `facebook.com: 2`).
    - Toàn bộ kiểm tra HTTPS Máy chủ trả về `200 OK`: `GET /parent/`, `GET /child/`, `GET /kids/`, `HEAD /kids/agent-setup.exe`, `HEAD /kids/extension.zip`, `HEAD /kids/agent-windows.zip`.
    - Nâng cấp `WIN-PVDT5LE5C5D` (`192.168.64.2`) tại chỗ qua `install-windows.ps1 -Mode Update -SkipWizard` (đã xác minh SHA-256 sau cài, `OGKAgentService` `Running`, `--companion` ở Session 1, DNS `Ethernet` `127.0.0.1`, `0` lỗi Application Event Log, `last_seen` tự cập nhật không cần ghép đôi lại).
  - **Xác minh Trực tiếp 2-VM & Tự động trên Windows ARM64:**
    - **Thăm dò đợt DNS trực tiếp + đồng bộ khẩn (`reddit.com`):** 5 truy vấn liên tiếp (`A`, `AAAA`, `HTTPS`, `A`, `AAAA`) đều trả về `REFUSED`; **đúng 1** hàng `blocked_domain` (`v1_activity_metadata.source='dns_filter'`) đến `WIN-OGK-SERVER` trong `~12.1 s` (nằm trong mục tiêu 10–30s). Kiểm tra socket cổng `8008`: `Listen=1, Established=2, TimeWait=3, CLOSE_WAIT=0`; `server-runtime.log` xác nhận lưu lượng có giới hạn (pulse `4s`, `HEAD` sức khỏe khay `10s`, heartbeat `60s`, `events/batch` chỉ khi có sự kiện).
    - **Windows ARM64 `pytest` (`C:\OGK-P3-Build`):** **`238/238`** passed (`test_v1_dashboards`, `test_lifecycle`, `test_contracts`, `test_pin_extension`, `test_agent_enforcement`, `test_dns_proxy`, và `test_agent_service` `mt05`/`mt06`/`mt09`; 1 lỗi thoáng qua do Defender AV khóa `os.replace` trong `%TEMP%` ở `test_foreground_coalescing_1_hour_volume_and_rapid_switch_fractional_attribution` đã đạt sạch trong `3.88s` khi chạy lại ngay).
    - **Windows ARM64 `node --test`:** **`42/42`** passed, `0` failed.
    - **Kiểm tra cô lập đa thiết bị, lưu giữ & xóa dữ liệu:** Xác nhận các lượt chặn đồng thời trên 2 thiết bị khác nhau KHÔNG bị gộp, các lượt chặn độc lập cách nhau `>30s` KHÔNG bị gộp, `retention.cleanup()` 90 ngày dọn `v1_activity_metadata` cùng `v1_activity`, và `DELETE /api/v1/children/{id}` xóa sạch `v1_activity_metadata` dưới `PRAGMA foreign_keys=ON`.
- **Xác minh Thủ công Tương tác Hai-VM (`1ca3caf`, Windows ARM64 — 6/6 PASS):**
  1. `MT-04`: Các lượt chặn điều hướng trình duyệt (`wikipedia.org`, `reddit.com`) được báo cáo chính xác và tách khỏi các đợt DNS 30 giây mà không đếm trùng; các hàng lịch sử được bảo toàn trung thực.
  2. `MT-05`: Không có popup gốc hiện sớm khi tự động gợi ý thanh địa chỉ Edge trong lúc tiện ích đang hoạt động (kể cả sau khi để New Tab nhàn rỗi >15s).
  3. `MT-06`: Báo cáo chặn ứng dụng đến Bảng điều khiển Phụ huynh trong mục tiêu trực tuyến 10–30 giây kèm `Đồng bộ gần nhất`.
  4. `UX-04`: Lịch sử thông báo gốc hiển thị giờ Việt Nam địa phương (`UTC+7`), không phải UTC.
  5. `UX-08` (danh tính báo cáo): `putty.exe` và bản đổi tên `test-app.exe` (cùng SHA-256) gộp sạch thành một mục `PuTTY` bảo toàn các tên tệp thực thi quan sát được.
  6. Kiểm tra nhanh hồi quy `MT-09`: Chuyển đổi Quản trị viên (`khanh`) ↔ Người dùng Chuẩn (`OGKChild`) vẫn giữ `OGKAgentService` `Running` và khay hiển thị.
- **Hạn chế Còn lại & Cổng Phát hành Còn Mở:**
  - Ở chế độ dự phòng chỉ-DNS (khi tiện ích trình duyệt bị tắt/không có), truy vấn prefetch `A`/`AAAA` từ trình duyệt không được bảo vệ vẫn có thể kích hoạt thông báo dự phòng chỉ-DNS (giới hạn tần suất 30s và không cướp tiêu điểm) vì riêng DNS không thể phân biệt tra cứu `A`/`AAAA` suy đoán với điều hướng có chủ ý nếu không làm suy yếu tính minh bạch chỉ-DNS.
  - Nghiệm thu cài đặt/gỡ cài đặt sạch tích hợp cuối (`MT-01`, `MT-03`) vẫn **PENDING** đến Giai đoạn 5.
  - Nghiệm thu Windows `AMD64` gốc (`F-P0-05`) vẫn **OPEN**.

## 6. P2 — Các cải tiến UX bắt buộc

### UX-01 và UX-02: Trình bày thông báo

Loại bỏ các hậu tố tổng hợp hiển thị như `×2`, `×5` và bộ đếm tương tự khỏi thông báo dành cho trẻ.

Bảo toàn cơ chế gộp nội bộ và chống spam cần thiết.

Không hiển thị danh sách trang web bị chặn trước đó trong các thông báo không liên quan, đặc biệt là thông báo hết giờ và lịch trình.

Sử dụng bố cục và tiêu đề thông báo riêng cho từng loại sự kiện.

Thông báo chỉ nên tập trung vào sự kiện hiện tại và các hành động phù hợp cho trẻ.

### UX-03 và UX-12: Câu chữ rõ ràng, thân thiện với trẻ

Thay các tiêu đề kỹ thuật chung chung như “Thông báo từ OGK-Agent” bằng câu chữ riêng theo sự kiện.

Ưu tiên tên ứng dụng thân thiện thay vì tên tệp thực thi thô ở những nơi đáng tin cậy.

Tránh mô tả lặp lại việc phụ huynh là nguồn tạo quy tắc.

Phân biệt rõ chặn trang web tường minh, hạn chế theo nhóm nội dung, hết giờ ứng dụng, hết tổng giờ ngày và hạn chế theo lịch trình.

Không tự bịa lý do khác với quyết định chính sách thực tế.

Cung cấp lối truy cập trực tiếp vào luồng gửi yêu cầu phù hợp ở những nơi được hỗ trợ.

### UX-04: Nhất quán múi giờ

Lịch sử thông báo gốc hiển thị mốc thời gian UTC trong khi trình duyệt và desktop Windows hiển thị giờ Việt Nam địa phương.

Xác minh quá trình tuần tự hóa và trình bày.

Giữ mốc thời gian chuẩn bên trong hệ thống khi phù hợp, nhưng chuyển đổi nhất quán mọi mốc thời gian hiển thị cho người dùng sang múi giờ địa phương mục tiêu.

Kiểm thử ranh giới ngày và chuyển đổi múi giờ.

### UX-05: Luồng báo chặn nhầm trang web

Khi trẻ mở luồng yêu cầu từ một trang web bị chặn, tên miền bị chặn phải được truyền vào yêu cầu dưới dạng trường có cấu trúc.

Phụ huynh không phải tự trích xuất tên miền từ đoạn giải thích tự do của trẻ.

Kiểm tra hợp lệ và chuẩn hóa tên miền ở phía máy chủ.

Hiển thị rõ tên miền và các tên miền con nào sẽ được cho phép trước khi xác nhận.

Không yêu cầu phụ huynh nhập lại thông tin mà OGK đã biết.

### UX-06: Quy tắc tên miền chồng lấn

Phụ huynh có hai quy tắc sau:

- `wikipedia.org`: Chặn.
- `www.wikipedia.org`: Cho phép.

Tên miền `www` vẫn truy cập được. Sau khi xóa quy tắc cho phép tường minh, mọi tên miền thử nghiệm đều bị chặn đúng.

Đây không phải lỗi khớp tên miền đã xác nhận.

Giải thích thứ tự ưu tiên quy tắc và quy tắc chồng lấn trên UI.

Hiển thị cảnh báo theo ngữ cảnh khi quy tắc tên miền cha và tên miền con xung đột.

Bảo toàn các ngoại lệ có chủ ý và ngữ nghĩa ưu tiên chính sách hiện có.

Đảm bảo quyết định giữa DNS Agent và Tiện ích mở rộng nhất quán.

### UX-07: Loại bỏ yêu cầu bắt buộc nhập tay tên tệp thực thi và mã SHA-256

**Đây là yêu cầu khả dụng bắt buộc của sản phẩm, không phải nâng cấp tùy chọn.**

Quy trình tạo quy tắc ứng dụng hiện tại buộc phụ huynh phải tự nhập tên tệp thực thi Windows và tự tính mã băm SHA-256.

Điều này không phù hợp với đối tượng người dùng phổ thông không rành kỹ thuật.

Phụ huynh không cần phải hiểu tên tệp thực thi, tên tiến trình, đường dẫn cài đặt ứng dụng, thuật toán băm hay PowerShell.

Không giải quyết vấn đề này chỉ bằng cách thêm hướng dẫn cách tính SHA-256.

Thiết kế lại quy trình tạo quy tắc ứng dụng thông thường sao cho Agent tự động thực hiện việc nhận diện kỹ thuật ứng dụng.

#### Quy trình phụ huynh kỳ vọng

1. Chọn thiết bị của trẻ.
2. Mở mục quản lý ứng dụng.
3. Tìm kiếm hoặc duyệt các ứng dụng được phát hiện trên thiết bị đó.
4. Chọn ứng dụng bằng tên hiển thị thân thiện và biểu tượng nếu có.
5. Chọn Cho phép hoặc Chặn.
6. Tùy chọn cấu hình giới hạn thời gian ngày riêng hoặc nhóm ứng dụng.
7. Lưu và áp dụng.

Không yêu cầu nhập tay tên tệp thực thi hay mã SHA-256 trong quy trình thông thường này.

#### Khám phá và danh mục ứng dụng

- Kiểm tra và tái sử dụng các cơ chế danh mục ứng dụng, quan sát tiến trình, siêu dữ liệu sử dụng ứng dụng và nhận diện tệp thực thi hiện có trước khi xây thêm hạ tầng mới.
- Hỗ trợ phát hiện ứng dụng trên máy tính của trẻ, bao gồm ứng dụng mới cài hoặc mới phát hiện.
- Tự động lấy tên tệp thực thi và tính SHA-256 ở phía Agent.
- Thực hiện băm hiệu quả, có bộ nhớ đệm giới hạn hợp lý và vô hiệu hóa khi tệp thay đổi.
- Trình bày tên ứng dụng thân thiện, biểu tượng và thông tin nhận diện liên quan ở nơi có thể lấy tin cậy.
- Tránh lộ đường dẫn tệp riêng tư không cần thiết hoặc nội dung hệ thống tệp không liên quan.
- Tránh thu thập tham số tiến trình nhạy cảm, tên tài liệu, tiêu đề cửa sổ hoặc thông tin ngoài mô hình quyền riêng tư hiện có.
- Không tải tệp thực thi lên máy chủ chỉ để nhận diện ứng dụng.
- Gắn phạm vi ứng dụng phát hiện được với đúng thiết bị đã ghép đôi.
- Phân biệt rõ ứng dụng đang sẵn có, mới phát hiện, không còn khả dụng hoặc đã thay đổi.

#### Giao diện phụ huynh

- Cung cấp danh sách ứng dụng đã phát hiện có thể tìm kiếm.
- Tái sử dụng hệ thống thiết kế OGK hiện có.
- Làm cho việc tạo quy tắc dễ hiểu mà không cần kiến thức kỹ thuật.
- Hiển thị rõ các trạng thái đang tải, trống, ngoại tuyến và đồng bộ.
- Cho phép phụ huynh yêu cầu làm mới danh sách ứng dụng khi phù hợp.
- Tránh các mục trùng lặp cho cùng danh tính ứng dụng.
- Tích hợp việc chọn ứng dụng phát hiện được vào luồng quản lý ứng dụng hiện có thay vì tạo giao diện tách rời không cần thiết.
- Giữ chi tiết tên tệp thực thi và SHA-256 trong mục nâng cao tùy chọn.
- Vẫn có thể giữ cách tạo quy tắc thủ công cho người dùng kỹ thuật, nhưng tuyệt đối không được là quy trình mặc định hay bắt buộc.

#### Bảo mật và ngữ nghĩa chính sách

Nhận diện tự động phải bảo toàn chứ không thay thế các đảm bảo bảo mật hiện có.

- Duy trì nhận diện và thực thi dựa trên SHA-256 khi tệp thực thi bị đổi tên.
- Không lùi về nhận diện chỉ theo tên tệp chưa xác minh chỉ để làm đơn giản giao diện.
- Đảm bảo siêu dữ liệu danh tính ứng dụng xuất phát từ Agent đã ghép đôi có phân quyền và tuân theo các yêu cầu xác thực, toàn vẹn hiện có.
- Kiểm tra hợp lệ việc tạo quy tắc ứng dụng ở phía máy chủ.
- Ngăn nhầm lẫn danh tính chéo thiết bị và chéo hồ sơ.
- Xử lý rõ ràng các tình huống cập nhật ứng dụng, đổi mã băm, phiên bản hợp lệ và tệp thực thi bị thay thế.
- Ghi nhận rõ hành vi chính sách dự kiến khi ứng dụng thay đổi danh tính.
- Không âm thầm nới rộng quy tắc cho phép hoặc làm suy yếu quy tắc chặn hiện có khi ứng dụng cập nhật.
- Bảo toàn ranh giới đặc quyền giữa trẻ và quản trị viên.
- Giữ các thành phần hệ thống và thiết yếu được bảo vệ an toàn khỏi việc tạo quy tắc không phù hợp theo mô hình chính sách hiện có.

#### Tiêu chí nghiệm thu

Sử dụng tài khoản phụ huynh mới và thiết bị máy con đã ghép đôi:

1. Cài đặt hoặc khởi chạy PuTTY trên máy tính của trẻ.
2. OGK phát hiện ứng dụng và hiển thị trong giao diện quản lý ứng dụng của phụ huynh.
3. Phụ huynh chọn PuTTY và tạo quy tắc chặn mà không cần nhập tên tệp thực thi hay mã băm SHA-256 nào.
4. Agent tự động cung cấp danh tính ứng dụng cần thiết.
5. PuTTY bị chặn thành công.
6. Một bản sao đổi tên có cùng mã SHA-256 vẫn bị chặn.
7. Phụ huynh có thể cho phép PuTTY trở lại mà không cần nhập thông tin kỹ thuật thủ công.
8. Phụ huynh có thể cấu hình giới hạn thời gian riêng cho PuTTY bằng cùng quy trình đơn giản đó.
9. Các trạng thái ngoại tuyến, danh mục cũ, thay đổi danh tính ứng dụng và đồng bộ được xử lý rõ ràng.
10. Các quy tắc tạo thủ công trước đây vẫn tương thích.
11. Các yêu cầu bảo mật và quyền riêng tư hiện có vẫn được đáp ứng.

Một phụ huynh không rành kỹ thuật phải có thể quản lý quy tắc ứng dụng từ đầu đến cuối mà không cần mở PowerShell, Command Prompt, Task Manager hay File Explorer.

### UX-08: Danh tính ứng dụng trong báo cáo

Bản gốc `putty.exe` và bản sao đổi tên `test-app.exe` có cùng mã SHA-256 và đều bị chặn chính xác.

Tuy nhiên, chúng xuất hiện như hai ứng dụng riêng biệt trong báo cáo tổng hợp.

Ở những nơi có thông tin danh tính đáng tin cậy:

- Nhóm các tệp nhị phân khớp nhau theo danh tính ứng dụng hoặc SHA-256.
- Dùng tên hiển thị ứng dụng dễ nhận biết trong báo cáo tổng hợp.
- Giữ lại các tên tệp thực thi quan sát được thực tế trong phần chi tiết chẩn đoán phù hợp.
- Duy trì tổng số lượt chặn chính xác.

Tránh gộp nhầm các ứng dụng không liên quan hoặc giả định các phiên bản hợp lệ khác nhau luôn có cùng mã băm.

Phối hợp triển khai với UX-07 để khám phá ứng dụng, tạo quy tắc, thực thi và báo cáo dùng chung ngữ nghĩa danh tính tương thích.

### UX-09: Cảnh báo hạn chế theo lịch trình

Thay đổi lịch trình để loại trừ khung giờ hiện tại đã khóa phiên của trẻ ngay lập tức.

Cơ chế thực thi hoạt động đúng, và mở lại lịch đã khôi phục quyền truy cập.

Cải thiện cảnh báo sớm trước khi đến khung giờ hạn chế.

Cân nhắc một khoảng thời gian ân hạn lưu công việc ngắn, được thông báo rõ ràng đối với các thay đổi lịch trình thông thường, phù hợp với ngữ nghĩa chính sách dự kiến.

Bảo toàn hành vi khóa ngay lập tức khi phụ huynh ra lệnh khóa tường minh.

Không tạo lỗ hổng lặp lại thời gian ân hạn hoặc làm suy yếu thực thi.

### UX-10: Giảm rào cản thiết lập ban đầu

Rà soát trải nghiệm thiết lập tin cậy HTTPS và cài đặt Tiện ích mở rộng.

- Làm cho hướng dẫn xác thực chứng chỉ dễ hiểu và ngắn gọn.
- Bảo toàn xác thực dấu vân tay chứng chỉ tường minh và cài đặt chứng chỉ tin cậy.
- Giải thích rõ vì sao cảnh báo bảo mật trình duyệt ban đầu xuất hiện và quy trình thiết lập an toàn giải quyết nó như thế nào.
- Tránh các cửa sổ console không cần thiết hiện phía sau hướng dẫn thiết lập đồ họa.
- Giảm các hướng dẫn lặp lại giữa trình cài đặt, `/kids/` và cổng của con trong khi vẫn giữ rõ các bước trọng yếu về bảo mật.
- Đảm bảo hướng dẫn dễ hiểu với phụ huynh phổ thông.
- Ưu tiên thư mục tiện ích trình duyệt đã đóng gói sẵn khi phù hợp để tránh các bước tải và giải nén không cần thiết.

Không loại bỏ các bước xác minh trọng yếu về bảo mật chỉ để giảm thao tác.

### UX-11: Chọn trình cài đặt đúng kiến trúc

Trang tải xuống Windows mô tả trình cài đặt ARM64 là khuyến nghị cho hầu hết máy tính Windows.

Sửa lại nhãn kiến trúc và cung cấp lựa chọn trình cài đặt phù hợp.

Không gắn nhãn tạo phẩm ARM64 là trình cài đặt Windows phổ quát.

Xác minh x64 gốc độc lập trước khi tuyên bố sẵn sàng phát hành x64.

## 7. Các bài kiểm thử thủ công đã thành công trước đó — bảo toàn các hành vi này

Các luồng sau đã hoạt động trong đợt kiểm thử thủ công trên Windows ARM64:

- Cài đặt máy chủ và trình hướng dẫn thiết lập.
- Truy cập mạng LAN.
- Xác thực chứng chỉ HTTPS và thiết lập tin cậy.
- Tải xuống trình cài đặt Agent khớp SHA-256.
- Cài đặt Agent và ghép đôi thiết bị.
- Tạo Mã PIN con và đăng nhập.
- Cài đặt Tiện ích mở rộng và kết nối ban đầu.
- Chặn và bỏ chặn trang web tường minh.
- Báo chặn nhầm và phê duyệt của phụ huynh.
- Thực thi giới hạn thời gian màn hình hàng ngày.
- Cảnh báo trước 1 phút và tự động khóa phiên Windows.
- Tiếp tục thực thi sau khi đăng nhập lại.
- Xin thêm giờ và phê duyệt.
- Thực thi lịch trình và khôi phục.
- Chặn và bỏ chặn ứng dụng.
- Thực thi dựa trên SHA-256 sau khi đổi tên tệp thực thi.
- Giới hạn thời gian riêng theo từng ứng dụng.
- Thực thi ngoại tuyến khi Máy chủ không khả dụng.
- Bảo vệ cốt lõi khi Tiện ích trình duyệt bị tắt.
- Phần lớn các kiểm tra duy trì sau khi khởi động lại máy.

Không làm suy thoái các luồng này.

Các quan sát này không thay thế độ phủ hồi quy tự động, xác minh x64 gốc hay nghiệm thu phát hành đầy đủ.

## 8. Các phát hiện KHÔNG được phân loại nhầm là lỗi OGK đã xác nhận

### Lỗi HTTP 400 cho example.com

Cùng sự cố HTTP 400 và HTTPS xảy ra trên cả VM máy con và VM máy chủ.

`www.example.com` vẫn truy cập được.

Không đủ bằng chứng xác lập OGK là nguyên nhân.

Không sửa đổi phần triển khai lọc DNS chỉ để xử lý quan sát này.

### Ngoại lệ tên miền con Wikipedia

Sự cố truy cập được `www.wikipedia.org` bắt nguồn từ một quy tắc Cho phép tường minh đang tồn tại chồng lấn lên quy tắc Chặn tên miền cha.

Sau khi xóa quy tắc Cho phép, tên miền đã bị chặn.

Không thay đổi ngữ nghĩa ưu tiên tên miền con đang hoạt động đúng khi chưa có lý do được ghi nhận.

### Cảnh báo SmartScreen

Trình cài đặt đã tải xuống thành công và xác minh khớp SHA-256 kỳ vọng bất chấp cảnh báo SmartScreen.

Coi chữ ký mã và uy tín là vấn đề phân phối, không phải bằng chứng trình cài đặt bị hỏng.

### Thiếu Tiện ích mở rộng trong hồ sơ người dùng Windows mới

Các tiện ích trình duyệt nhìn chung được cài theo từng hồ sơ trình duyệt.

Việc không có Tiện ích trong một tài khoản Windows mới tạo tự thân không phải bằng chứng cho thấy bảo vệ Agent cấp máy bị lỗi.

Sự cố riêng về việc Dịch vụ Agent bị dừng vẫn là lỗi nghiêm trọng.

### Báo cáo PuTTY bị trễ

Các sự kiện cuối cùng vẫn xuất hiện.

Hãy điều tra độ trễ đồng bộ thay vì giả định telemetry bị mất vĩnh viễn.

## 9. Kế hoạch thực thi

### Giai đoạn 1 — Khắc phục nghiêm trọng Dịch vụ Windows

- MT-09.
- Xác minh trên tài khoản Quản trị viên và Người dùng Chuẩn thực tế.
- Xác minh các ranh giới bảo vệ và đặc quyền.

### Giai đoạn 2 — Độ tin cậy của runtime và trình cài đặt

- MT-08.
- MT-02.
- MT-03.
- MT-01.

### Giai đoạn 3 — Độ chính xác của báo cáo và thông báo

- MT-04.
- MT-05.
- MT-06.
- UX-04.
- Phần báo cáo của UX-08.

Phối hợp các thay đổi danh tính ứng dụng với Giai đoạn 4 trước khi tạo thay đổi lược đồ hoặc danh tính không tương thích.

### Giai đoạn 4 — Các cải tiến khả dụng bắt buộc

Chia thành hai giai đoạn con tuần tự:

- **Giai đoạn 4A — Cải tiến UX chức năng (ĐÃ TRIỂN KHAI & TỰ ĐỘNG PASS trên macOS; chờ nghiệm thu tương tác Windows ARM64 + AMD64):**
  - **Luồng công việc 1 (`fa02745` — `UX-07`, `UX-08`):** Khám phá ứng dụng phía Agent không lộ đường dẫn (`agent/app_inventory.py`), bảng bổ sung `v1_device_app_inventory` (xóa trong `lifecycle.py`), `POST /api/v1/agent/app-inventory`, `GET /api/v1/devices/{id}/apps`, `POST /api/v1/devices/{id}/apps/refresh`, bộ chọn ứng dụng phát hiện có tìm kiếm trên UI Phụ huynh tạo quy tắc SHA-256 bằng 1 cú nhấp & xử lý đổi mã băm/trùng tên/ngoại tuyến, và phối hợp `display_name` của `UX-08` trong báo cáo nhóm theo SHA-256.
  - **Luồng công việc 2 (`0c4422e`, `49cb0a4` — `UX-01`, `UX-02`, `UX-03`, `UX-12`):** Tiêu đề/nội dung thông báo tiếng Việt thân thiện với trẻ theo từng loại sự kiện (`classify_notice`), bỏ hậu tố `(×N)` hiển thị, cô lập lịch sử tên miền bị chặn gần đây chỉ trong thông báo chặn tên miền, bảo toàn dòng tác giả quy tắc NT1, và các nút hành động trực tiếp (`Báo chặn nhầm`, `Xin thêm giờ`, `Mở Góc của con`).
  - **Luồng công việc 3 (`09de827` — `UX-05`, `UX-06`):** Bảng bổ sung `v1_request_contexts` (xóa trong `lifecycle.py` & `retention.py`) thống nhất khiếu nại từ Web Con và khay kèm `domain`/`block_kind` đã kiểm tra hợp lệ, thẻ tên miền có cấu trúc trên Web Con (không phải gõ lại tên miền), tự động điền sẵn cho `allow_domain` trong Hộp thư Phụ huynh + xem trước phạm vi, và cảnh báo trực tiếp `detectDomainRuleConflicts()` cho các ghi đè cha/con chồng lấn, dư thừa và trùng lặp.
  - **Luồng công việc 4 (`702af90` — `UX-09`):** Cảnh báo sớm 5 phút + 1 phút trước khung giờ lịch bị khóa và thời gian ân hạn lưu công việc 60 giây một lần duy nhất, không lặp lại, đo bằng đồng hồ đơn điệu khi siết lịch trực tiếp cho phiên đang mở khóa hoạt động (bảo toàn `lock_now` tức thì và khóa ngay khi khởi động/ngoài lịch).
  - **Luồng công việc 5 (`81bf1b4` — `UX-10`, `UX-11`):** Phát hiện chính xác trình cài đặt `x64` so với `ARM64`, hỗ trợ tải xuống hai kiến trúc `/kids/agent-setup-{arch}.exe` (không bao giờ gắn nhãn ARM64 là khuyến nghị cho hầu hết PC Windows), giải thích rõ cảnh báo HTTPS mạng LAN tự ký trên `/kids/`, ưu tiên thư mục đóng gói sẵn `C:\Program Files\OGK-Agent\extension` trước khi giải nén ZIP trên `/kids/` và `/child/`, và vệ sinh `CREATE_NO_WINDOW` cho các lệnh tiến trình con thiết lập Windows.
- **Giai đoạn 4B — Tinh chỉnh UI/UX Bảng điều khiển Phụ huynh (ĐÃ TRIỂN KHAI & TRIỂN KHAI LÊN `WIN-OGK-SERVER` tại `73eecb2`; chờ người dùng đánh giá trước khi chuyển sang Bảng điều khiển Con / Companion / Tiện ích / Trình cài đặt / Dọn dẹp):**
  - **Luồng công việc 1 (`9f94feb`):** Chuẩn hóa thuật ngữ tiếng Việt chuẩn (`Yêu cầu của con`, `Hồ sơ của con`) và tinh chỉnh design token (`design-system/tokens.json`, `design-system/terminology.json`, sinh lại đủ `17` tài nguyên), thu gọn thanh bên `232px`, huy hiệu thanh trên nhận biết phạm vi, thẻ `<select>` không trống rỗng khi chưa có thiết bị, trang Đăng nhập gọn không còn đoạn giới thiệu tính năng thừa, sửa độ tương phản hover của `.schedule-view-btn`, và thiết lập nhất quán các thành phần nút/bảng/thanh công cụ/trạng thái trống.
  - **Luồng công việc 2 (`bf611c2`):** Dựng lại trang Ứng dụng & Trang web — khôi phục bảng `Quy tắc ứng dụng` gọn làm nội dung chính, đưa danh mục ứng dụng phát hiện vào hộp thoại `+ Thêm ứng dụng` có tìm kiếm riêng (`#add-app-modal`) kèm lọc nhiễu (`IEDIAGCMD.EXE`, `IEXPLORE.EXE`, `TabTip.exe`, `wab.exe`, `wabmig.exe`, `StoreDesktopExtension.exe`, các daemon khách VM ở cả `agent/app_inventory.py` và UI Phụ huynh trong khi giữ ứng dụng người dùng Microsoft hợp lệ và nút bật/tắt mục nền tùy chọn), đưa `Quy tắc trang web` lên chính với bảng gọn + cảnh báo xung đột trực tiếp + các thẻ phụ dịu mắt hơn cho `Trang học tập & an toàn` và `SafeSearch`, và căn chỉnh bảng `Nhóm nội dung` bỏ huy hiệu trạng thái thừa.
  - **Luồng công việc 3 (`44b2b1d`):** Làm phẳng bố cục KPI Tổng quan (bỏ thẻ bọc lồng nhau & câu chữ trạng thái 0/hành động nhanh thừa, loại trừ tiến trình nội bộ OGK/hệ thống khỏi Top 5 Tổng quan mặc định), thay khối bộ lọc Báo cáo bằng thanh công cụ một hàng gọn + ngày bắt đầu tùy chỉnh đóng/mở được + mốc đồng bộ căn phải, ẩn biểu đồ tuần thừa cho khung 7 ngày, sửa tỷ lệ/độ tương phản biểu đồ cột SVG toàn chiều rộng và phân biệt thiếu dữ liệu với giá trị 0, hợp nhất xếp hạng Ứng dụng & Trang web kèm phân biệt trung thực giữa dữ liệu cũ không mã băm với SHA-256 và mục thu gọn `Ứng dụng hệ thống & nền`, và đưa số đếm DNS thô & phân tách trình duyệt/DNS vào mục mở rộng dần `Chi tiết kỹ thuật`.
  - **Luồng công việc 4 (`2afa697`):** Tinh chỉnh Thời gian sử dụng (nhãn ngày thường/cuối tuần tự giải thích, múi giờ tiếng Việt tự nhiên `Giờ Việt Nam (UTC+7)`, bảng giới hạn nhóm gọn), Yêu cầu của con (`Yêu cầu của con` dạng hộp thư phẳng phân biệt lời nhắn con và phản hồi phụ huynh), Thiết bị (thẻ gọn, `Liên kết đăng nhập cho con`, menu tràn `Khác ▾`, IP thu gọn trong lịch sử ghép đôi), Dòng thời gian Nhật ký (bỏ nhiễu số phiên bản ở tiêu đề), và Quyền riêng tư (dải tóm tắt thời gian lưu giữ, công bố thu thập danh mục ứng dụng Giai đoạn 4A chính xác, Vùng Nguy hiểm rõ ràng).
  - **Luồng công việc 5 (`73eecb2`):** Xác minh trực quan/đáp ứng trên các khung hình `1920`–`390px`, các bản tinh chỉnh nhỏ (bóng thanh bên di động khi đóng, flex ô nhập phản hồi hộp thư, cách diễn đạt nhật ký), và ghi lại ngắn gọn các nguyên tắc UI/UX trong `DESIGN.md`.
- **Giai đoạn 4B.1 — Hoàn thiện UI/UX Cuối cùng Bảng điều khiển Phụ huynh (ĐÃ TRIỂN KHAI & TRIỂN KHAI LÊN `WIN-OGK-SERVER` tại `13c8daa`; chờ người dùng đánh giá trước khi đóng băng Bảng điều khiển Phụ huynh và chuyển sang các bề mặt còn lại):**
  - **Tệp đã thay đổi (`13c8daa`):** `backend/app/assets/v1-reports.js`, `backend/app/assets/v1.css`, `parent-app/index.html`, `parent-app/script.js`, `parent-app/parent-views.js`, `parent-app/policy-editor.js`, `parent-app/lifecycle.js`, `DESIGN.md`, `frontend-tests/v1.test.cjs`.
  - **Các tinh chỉnh đã triển khai theo từng trang:**
    - **Thanh trên toàn cục, thuật ngữ & định dạng:** Bỏ `#device-conn-badge` trùng lặp cạnh tiêu đề trang khi `#device-select` đã hiển thị trạng thái trực tuyến/ngoại tuyến của thiết bị (chỉ giữ `Tổng hợp N thiết bị` riêng cho Báo cáo tổng hợp nhiều thiết bị); chuẩn hóa `"Ứng dụng & Trang web"` / `"Trang web"`, `"3 giờ 10 phút"` (qua `formatMinutesCompact`/`formatDurationHuman` dùng chung, hiển thị trung thực `< 1 phút` cho 1–29s), `"Windows Terminal"` (`WindowsTerminal.exe`), `"Giới hạn (phút/ngày)"`, và chốt 7 nguyên tắc UX trong `DESIGN.md` Phần 6.
    - **Tổng quan (`Tổng quan`):** Bỏ phụ đề `"Gỡ khóa thủ công"` dưới nút `Mở khóa` để cả 3 Hành động Nhanh thẳng hàng đều nhau (chuyển giải thích ngữ cảnh vào `#exception-drawer` và thuộc tính `title` hỗ trợ truy cập); đồng bộ màu chữ KPI thời gian còn lại (`data-level="warn|high"`) với trạng thái cảnh báo của thanh tiến độ; bỏ trùng lặp `"Máy tính của b · b"` và các huy hiệu mã hex/xác minh thô khỏi Top 5 Ứng dụng.
    - **Báo cáo Hoạt động (`Báo cáo hoạt động`):** Thanh công cụ gọn ẩn `"Chọn ngày bắt đầu"` khi ô ngày tùy chỉnh đang mở, thêm tóm tắt khoảng `dd/mm/yyyy – dd/mm/yyyy`, bỏ trạng thái trực tuyến/ngoại tuyến lặp lại khỏi bộ lọc thiết bị báo cáo; giảm nhẹ chiều cao biểu đồ SVG (`172px` Thời lượng, `162px` Lượt chặn); làm tròn thời lượng chi tiết theo ngày cho khớp biểu đồ/KPI; thay các hàng `"Chi tiết kỹ thuật"` toàn chiều rộng bằng nút mũi tên căn phải gọn `<details class="rank-inline-disclosure">`; chuẩn hóa hiển thị `"PuTTY suite"` → `"PuTTY"`; vẽ thanh tỷ trọng trung thực theo đúng `%` thực tế kèm chú thích mẫu số rõ ràng; đổi tiêu đề Trang web thành `"Thời gian trên trang web"` và bỏ số thứ hạng trang trí ở Nhóm nội dung trong khi vẫn sắp xếp giảm dần.
    - **Thời gian Sử dụng (`Thời gian sử dụng`):** Giới hạn bề rộng ô nhập số ngày thường/cuối tuần để cả 4 thẻ chọn nhanh nằm trên một hàng; đơn giản hóa hiển thị múi giờ thành `"Giờ Việt Nam (UTC+7)"`, rút gọn gợi ý thành `"Nhấn hoặc kéo để chọn giờ · 30 phút/ô"`, đổi tên cột tổng lưới lịch từ `"Tổng"` thành `"Giờ mở"`, thu gọn ô chọn giờ bắt đầu/kết thúc trong `"Chỉnh theo khung giờ"` (`106px`) và nút chữ thường `"+ Thêm khung giờ"`.
    - **Ứng dụng & Trang web (`Ứng dụng & Trang web`):** Thêm màu ngữ nghĩa đạt WCAG AA cho dropdown Cho phép/Chặn/Hỏi kèm nhãn chữ; thay nút `"Chi tiết"` dài của Ứng dụng bằng nút mũi tên có viền gọn (`.btn-icon-compact`); làm dịu thẻ `Trang học tập & an toàn` (viền trái xanh tinh tế + nền trung tính); thu gọn `SafeSearch` thành các hàng nhà cung cấp gọn + MỘT mục mở rộng `Chi tiết kỹ thuật` gộp chung và huy hiệu đồng bộ trung thực (`Đang áp dụng` / `Chờ đồng bộ` / `Chưa áp dụng`); bỏ mô tả Nhóm nội dung hiển nhiên dưới mỗi hàng và cất chi tiết phạm vi vào mục thu gọn `Phạm vi phân loại của từng nhóm nội dung`.
    - **Yêu cầu của con (`Yêu cầu của con`):** Siết khoảng đệm thẻ, đặt lời nhắn của con độ đậm thường (`400`), làm dịu viền phản hồi phụ huynh, nới rộng `<select>` hành động để `"Đồng ý: Cho phép trang web"` vừa trên một dòng.
    - **Thiết bị (`Thiết bị`):** Thay các hàng trạng thái kéo giãn bằng lưới gọn 2×2 `.device-status-grid` và đổi tên `"Thực thi"` → `"Chế độ sử dụng"`.
    - **Nhật ký Thay đổi Quy tắc (`Nhật ký thay đổi quy tắc`):** Viết lại `describeAuditEntry()` để so sánh `before.policy` / `after.policy` đã lưu thành tiêu đề cụ thể ở cấp quy tắc (`Chặn ứng dụng PuTTY`, `Cho phép trang web wikipedia.org`, `Đổi giới hạn ngày thường: 120 → 200 phút`, `Cập nhật lịch sử dụng (Thứ 2)`) trong khi giữ phiên bản nội bộ/IP/JSON trong `Chi tiết kỹ thuật` và bảo toàn phương án dự phòng trung thực khi mục lịch sử cũ thiếu payload trước/sau.
    - **Quyền riêng tư & Dữ liệu (`Quyền riêng tư & Dữ liệu`):** Cô đọng gạch đầu dòng thành các ý dẫn từ khóa dễ quét, bảo toàn 100% nội dung công bố quyền riêng tư, danh mục ứng dụng Giai đoạn 4A, lưu giữ và xóa ngoại tuyến; rút gọn trạng thái trống lịch sử xóa.
    - **Hộp thoại & Hộp thoại PIN (`#pin-modal`):** Hợp nhất tên thiết bị, trạng thái kết nối và trạng thái PIN vào một khối ngữ cảnh duy nhất (bỏ tên thiết bị trùng và ngoặc trạng thái lồng nhau), bỏ câu lặp `"6–12 chữ số"`, đổi nút hủy thành `"Hủy"`, và căn phải các nút hành động hộp thoại (`.modal-actions-end`).
  - **Các quyết định thiết kế chính, phát hiện & mục hoãn:**
    1. **Nhóm danh tính ứng dụng (`4.2.C`):** Các hàng `app_stop` lịch sử trước Giai đoạn 3 không có `app_sha256`. Gộp hàng lịch sử không mã băm với hàng đã xác minh SHA-256 chỉ theo tên tệp là không an toàn nên cố ý hoãn lại; các danh tính chưa chắc chắn/khác biệt được giữ riêng với nhãn nội tuyến nhẹ `(dữ liệu cũ)` / `(bản #N)` và đầy đủ mã xác minh/mã băm trong mục mũi tên của từng hàng.
    2. **Phát hiện hạch toán tiến trình OGK Agent / hệ thống (`4.2.D`):** Đã xác minh trong `backend/app/services/core_reports.py` rằng `overall_seconds` được lấy nghiêm ngặt từ `v1_heartbeat_usage` (bộ đếm phiên Windows đã mở khóa, độc lập với cửa sổ tiền cảnh) trong khi `top_apps` lấy từ các khoảng tiền cảnh `app_stop`. Thời gian tiền cảnh của `OGK-Agent.exe` **không** đếm trùng vào `overall_seconds`, tuy nhiên hiển thị nó trong Top Ứng dụng chính dễ gây bối rối cho phụ huynh; UI tách tiến trình OGK/hệ thống vào mục thu gọn `Ứng dụng hệ thống & nền (N)` mà không sửa bản ghi DB lịch sử hay ngữ nghĩa hạch toán.
    3. **Biểu tượng riêng từng ứng dụng (Ưu tiên 3 tùy chọn):** Bỏ qua việc xây dựng hệ thống trích xuất/đồng bộ biểu tượng mới để tránh rủi ro phát hành; giữ huy hiệu ký tự đồng nhất gọn gàng.
  - **Ảnh chụp màn hình xác minh trực quan (fixture cô lập tại `http://localhost:18008/parent/`):** 21 ảnh quét toàn bộ (`p4b1_01`..`p4b1_17`), 5 ảnh kiểm tra nhanh tinh chỉnh nhỏ (`p4b1_fix_01`..`05`), 11 ảnh chỉnh sửa sau nghiệm thu thủ công (`p4b1c_01`..`p4b1c_09`), và 11 ảnh chỉnh sửa cuối cùng (`p4b1f_01_reports_usage.png` .. `p4b1f_11_screentime_hover.png`) lưu tại `/Users/khanhnguyen/.gemini/antigravity/brain/9595d9a0-af90-4654-8326-dedbc2253753/browser_sandbox/screenshots/`.
  - **Các quan sát Giai đoạn 4B còn lại được hoãn (chờ người dùng đánh giá Bảng điều khiển Phụ huynh trước khi tiếp tục):**
    1. **Tính nhất quán đường dẫn thư mục tiện ích đóng gói kèm:** Bản đóng băng PyInstaller đặt tiện ích đóng gói kèm tại `C:\Program Files\OGK-Agent\_internal\extension`, trong khi văn bản trên `/kids/` và `/child/` trích dẫn `C:\Program Files\OGK-Agent\extension`.
    2. **Cô đọng câu chữ Web Con:** Cô đọng các câu lặp lại trong `#child-ext-desc`.
    3. **Tính nhất quán DPI & khoảng cách hộp thoại desktop Windows:** Chuẩn hóa độ dài xuống dòng, khoảng đệm thẻ và chiều rộng nút trên `setup_wizard.py`, `server_wizard.py`, `server_tray.py`, `extension_guide.py` và `child_tray.py` ở tỷ lệ DPI Windows 100%–150%.
    4. **Build lại Agent cho bộ lọc nhiễu `agent/app_inventory.py`:** Đã có trong kho mã ở `bf611c2`; UI Phụ huynh đã lọc ngay các danh mục lưu sẵn trên VM, còn việc build lại tệp nhị phân Agent gốc chờ phê duyệt Giai đoạn 4B/Giai đoạn 5.

### Giai đoạn 5 — Hồi quy đầy đủ và xác minh phát hành

- Chạy toàn bộ bộ kiểm thử hồi quy tự động.
- Chạy đầy đủ các bài kiểm thử tích hợp Windows gốc.
- Build lại và xác minh các tạo phẩm phát hành.
- Xác minh cài đặt sạch trên cả VM Máy chủ và VM Máy con.
- Xác minh cài đặt dưới tài khoản quản trị viên rồi sử dụng bình thường dưới tài khoản Người dùng Chuẩn.
- Xác minh các quy trình gỡ cài đặt và cài đặt lại.
- Xác minh thực thi ngoại tuyến, hành vi kết nối lại và duy trì sau khởi động lại.
- Thực hiện xác minh Windows x64 gốc riêng biệt.
- Ghi nhận trung thực các hạn chế còn lại.
- Đưa ra đánh giá GO/NO-GO dựa trên bằng chứng đối chiếu với SPEC và ma trận AMD64 gốc bắt buộc trong tài liệu phát hành hiện có.

#### Danh sách vệ sinh kho mã hoãn lại (từ đợt kiểm toán Giai đoạn 0)

Không thực hiện cho đến khi xác minh xong khắc phục chức năng/UX của Giai đoạn 1–4. Bảo toàn các thành phần bảo vệ tương thích/an toàn Nhóm D (`parent-app/style.css`, `dashboard.css`, `Tailwind-LICENSE`, `child-app/v1.html`, `agent/anti_tamper/*`, `kiosk_lock.py`, `tray_companion.py`, `agent/lan_discovery.py`, `fonts.css` + `fonts/`, `qr-svg.js`, `update-windows.ps1`, `CaiDat_MayCon.bat`, `KhoiDong_ChaMe.*`, `requirements.txt` tương thích, và `.venv/local-data/`):

- [ ] **Đồng bộ tài liệu Nhóm B:** Cập nhật `DESIGN.md` (`13` → `17` tài nguyên sinh tự động), `README.md`, `PROGRESS.md`, `AUDIT.md`, `docs/onboarding-overhaul.md` (bảng Phần 4 & thứ tự `## 8` / `## 7`), hợp nhất `docs/windows-amd64-handoff.md` với `docs/onboarding-overhaul.md` Phần 8, và làm mới `docs/evidence/onboarding-screenshots/`.
- [ ] **Dọn dẹp tài nguyên/stub chết rủi ro thấp Nhóm C (xác minh + hồi quy đầy đủ):** Xóa `style.css` ở gốc không dùng, `child-app/style.css`, `child-app/script.js`, `backend/app/assets/dashboard.js`, `agent/cloud_sync.py`, và `parent-app/parent_dashboard.py` / `child-app/child_dashboard.py` đã ngừng dùng (tránh đóng gói các tệp `.py` stub dưới điểm gắn tĩnh `/parent/` và `/child/`).
- [ ] **Sửa lỗi tạo thư mục lạc khi chạy pytest trên macOS:** Ngăn `backend/tests/test_phase2_edge_cases.py` (`test_checkpoint_directory_invokes_windows_protected_files`) thay đổi `os.name = 'nt'` trong các thao tác `Path` POSIX.
- [ ] **Cố ý giữ lại trong thời gian đóng băng tính năng (`F-P2-12`):** Giữ nguyên các router/model backend cũ có cổng chặn và các fixture tương thích trừ khi được cho phép rõ ràng.

Không tuyên bố sẵn sàng phát hành khi một vấn đề nghiêm trọng hoặc cổng xác minh gốc bắt buộc vẫn còn mở.

## 10. Hướng dẫn thực hiện ngay

**CHỈ bắt đầu với Giai đoạn 1.**

Trước tiên hãy tái lập MT-09 và đưa ra chẩn đoán ngắn gọn dựa trên bằng chứng.

Sau đó triển khai bản sửa hoàn chỉnh nhỏ nhất, bổ sung kiểm thử hồi quy và xác thực hành vi trên VM Máy con Windows ARM64 thực tế bằng cả tài khoản Quản trị viên lẫn Người dùng Chuẩn, hoặc một môi trường kiểm thử Windows cô lập tương đương nếu VM ban đầu không khả dụng. Nếu không thể thực hiện xác minh tương tác, hãy cung cấp các bước thủ công chính xác và giữ MT-09 ở trạng thái chưa giải quyết chờ bằng chứng.

Bảo toàn toàn bộ danh sách tồn đọng phía trên cho các giai đoạn tiếp theo.

Không chuyển sang Giai đoạn 2 cho đến khi Giai đoạn 1 đã được xác minh và đồng đội/lập trình viên phê duyệt tiếp tục.

Khi kết thúc Giai đoạn 1, hãy báo cáo:

- Nguyên nhân gốc đã xác nhận kèm tham chiếu mã nguồn.
- Bằng chứng tái lập trước khi sửa.
- Các tệp đã thay đổi và lý do.
- Tác động bảo mật.
- Các kiểm thử tự động đã bổ sung và kết quả.
- Kết quả kiểm thử trên VM gốc kèm bằng chứng thực tế.
- Các hạn chế còn lại.
- Mã commit.
- Các bước thủ công cần người dùng thực hiện, nếu có.
- Trạng thái PASS/FAIL rõ ràng cho MT-09.

Nếu không thể tái lập hoặc xác minh sự cố, hãy báo cáo là chưa giải quyết thay vì tuyên bố thành công.

Ưu tiên tính đúng đắn và bảo mật hơn các cải thiện hình thức.

Với các giai đoạn sau, phải xin phê duyệt trước khi mở rộng phạm vi vượt ngoài các phát hiện được ghi nhận tại đây. Không bỏ qua các yêu cầu khả dụng bắt buộc chỉ vì chức năng kỹ thuật bên dưới đã hoạt động.
