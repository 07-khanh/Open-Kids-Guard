# Hệ thống thiết kế OpenGuard Kids

OpenGuard Kids duy trì một hệ thống thiết kế tập trung, ưu tiên ngoại tuyến (offline-first) dùng chung trên cả bốn giao diện, đồng thời giữ nguyên kiến trúc thông tin độc lập của từng giao diện:

1. **Ứng dụng web Phụ huynh** (`parent-app/`, `backend/app/assets/`, `/kids/`) — không gian quản lý hai cột có thanh bên (sidebar).
2. **Ứng dụng web của Con** (`child-app/`) — cổng thông tin nhẹ nhàng, 4 thẻ, phù hợp lứa tuổi (*Góc của con*).
3. **Browser Extension** (`browser-extension/`) — trang báo chặn đóng gói ngoại tuyến và cửa sổ popup trạng thái gọn 360px.
4. **Ứng dụng đồng hành Windows** (`agent/ui_theme.py`, `agent/child_tray.py`, `agent/notice_manager.py`, `agent/setup_wizard.py`) — ứng dụng đồng hành máy tính và trình hướng dẫn thiết lập gọn nhẹ thuần Tkinter/ttk.

Không sử dụng bất kỳ CDN bên ngoài, máy chủ phông chữ bên ngoài hay framework UI bổ sung nào; toàn bộ tài nguyên hoạt động ngoại tuyến 100% trong mạng LAN gia đình.

---

## 1. Nguồn chân lý duy nhất

Chỉ các tệp nằm trong [`design-system/`](../design-system/) được bảo trì thủ công:

| Tệp nguồn | Trách nhiệm |
| --- | --- |
| [`design-system/tokens.json`](../design-system/tokens.json) | Các token chuẩn độc lập nền tảng: màu thương hiệu, bề mặt, viền, văn bản, màu ngữ nghĩa đạt WCAG AA, màu trực quan hóa dữ liệu, kiểu chữ web và desktop, thang khoảng cách 4px, bo góc, đổ bóng, chuyển động và độ rộng bố cục đáp ứng. |
| [`design-system/terminology.json`](../design-system/terminology.json) | Bộ từ vựng tiếng Việt chuẩn hiển thị cho người dùng (kết nối, đồng bộ chính sách, thực thi, thời gian màn hình, yêu cầu, lý do chặn, đăng ký thiết bị, danh mục, nhóm ứng dụng, lệnh, kiểm toán, trạng thái dữ liệu, huy hiệu extension). Cho phép cách diễn đạt phù hợp theo ngữ cảnh phụ huynh hay con mà không dùng thuật ngữ hàn lâm/kỹ thuật. |
| [`design-system/brand/*.svg`](../design-system/brand/) | Các mẫu vector chuẩn (`logo-shield.svg`, `icon-clock.svg`, `icon-shield-alert.svg`, `icon-device.svg`) sử dụng biến giữ chỗ token `{{color.*}}`. |
| [`design-system/generate.py`](../design-system/generate.py) | Trình sinh mã xác định và kiểm tra độ lệch viết bằng thư viện chuẩn Python thuần (không cần Pillow hay bước build Node). |

---

## 2. Các tệp biểu diễn theo nền tảng được sinh tự động (Không chỉnh sửa thủ công)

Mọi tệp sinh tự động đều có tiêu đề `GENERATED FILE — DO NOT EDIT MANUALLY`. Luôn chỉnh sửa tệp nguồn trong `design-system/` rồi chạy lại trình sinh mã:

```bash
python design-system/generate.py
```

Để xác minh không có tệp sinh tự động nào bị lệch so với nguồn chuẩn (được dùng bởi bộ kiểm thử tự động và quy trình đóng gói Windows):

```bash
python design-system/generate.py --check
```

### Đầu ra sinh tự động (13 tệp)

| Nền tảng đích | Tệp được sinh | Nơi sử dụng |
| --- | --- | --- |
| CSS Web Phụ huynh & Con | `backend/app/assets/tokens.css` | `@import url('./tokens.css')` ở đầu tệp `backend/app/assets/v1.css` (và được kế thừa bởi `child-app/child.css`). |
| JS Web Phụ huynh & Con | `backend/app/assets/ogk-terminology.js` | Được import dưới dạng ES module (`OGK_TERMS`, `OGK_TOKENS`, `OGK_BRAND_ASSETS`) bởi `v1-reports.js`, `device-status.js`, `onboarding-guide.js`, `parent-views.js`, `policy-editor.js`, `child-views.js`. |
| Tài nguyên thương hiệu Web dùng chung | `backend/app/assets/brand/{logo-shield,icon-clock,icon-shield-alert,icon-device}.svg` | Được tham chiếu qua `/assets/brand/*.svg` trên `parent-app/index.html`, `parent-app/v1-auth.html`, `child-app/index.html`, `child-app/v1.html`, và `backend/app/kids_app.py`. |
| CSS Browser Extension | `browser-extension/tokens.css` | Các biến CSS ngoại tuyến tự chứa + các thành phần cơ bản `.ogk-*` (`ogk-brand`, `ogk-card`, `ogk-badge`, `ogk-btn`, `ogk-callout`, `ogk-empty`) được nạp bởi `blocked.html` và `notices.html`. |
| JS Browser Extension | `browser-extension/ogk-design.js` | Script thuần `globalThis.OGKDesign` được nạp bởi `worker.js` (`importScripts`), `blocked.html`, và `notices.html` cho màu huy hiệu, tiêu đề và nhãn tiếng Việt. |
| Biểu tượng Browser Extension | `browser-extension/icons/icon-{16,32,48,128}.png` | Các tệp PNG RGBA dựng xác định lấy mẫu siêu cấp 2× từ hình học khiên+ngôi nhà chuẩn và token `color.brand.*`, được tham chiếu trong `browser-extension/manifest.json`, `blocked.html`, và `notices.html`. |
| Ứng dụng đồng hành Windows Tkinter | `agent/design_tokens.py` | Được import bởi `agent/ui_theme.py`, `agent/child_tray.py`, và `agent/notice_manager.py`. Được đăng ký trong `agent/bundle_check.py` (`CORE_MODULES`) và `packaging/windows-agent.spec` (`hiddenimports`). |

---

## 3. Nhận diện thị giác cốt lõi

Giữ nguyên ngôn ngữ thị giác đã thiết lập của OpenGuard Kids qua mọi bản cập nhật:

- **Màu thương hiệu chính:** Xanh hoàng gia `#2E54DB` (hover `#2344BC`, soft `#EEF2FF`, tint `#F0F4FF`, outline `#C7D2FE` — đạt chuẩn WCAG AA).
- **Màu nhấn thương hiệu:** Vàng hổ phách ấm `#F6B91E` (soft `#FEF7E0`, hover `#B45309`) — dùng cho biểu tượng ngôi nhà bên trong tấm khiên và các điểm nhấn cảnh báo/nổi bật.
- **Bề mặt:** Nền trung tính dịu `#F5F7FA`, thẻ trắng sắc nét `#FFFFFF`, bề mặt phụ `#F8F9FC`, viền mặc định `#E5E8EF`.
- **Văn bản:** Xám đá đậm chính `#1E2433`, phụ `#475569`, mờ `#5A6577`, vô hiệu `#64748B`.
- **Trạng thái ngữ nghĩa (độ tương phản chữ đạt WCAG AA):**
  - Thành công: cơ bản `#2EC46C`, hover/đậm `#15803D`, nền `#E9F9F0`, chữ `#166534`, viền `#A7F3D0`.
  - Cảnh báo: cơ bản `#F6B91E`, hover/đậm `#B45309`, nền `#FEF6E0`, chữ `#92400E`, viền `#FDE68A`.
  - Nguy hiểm: cơ bản `#EF4444`, đậm `#DC2626`, hover `#B91C1C`, nền `#FEECEC`, chữ `#B91C1C`, viền `#FECACA`.
  - Trung tính: nền `#F1F5F9`, chữ `#475569`, viền `#CBD5E1`.
- **Kiểu chữ (Typography):**
  - Web: `'Plus Jakarta Sans'` đóng gói cục bộ (qua `backend/app/assets/fonts.css`) với dự phòng `'Inter'` / sans hệ thống (`--font-sans`), `'JetBrains Mono'` đóng gói cục bộ / monospace hệ thống (`--font-mono`), cỡ chữ gốc 14px cho phụ huynh / 14.5px cho con.
  - Ứng dụng đồng hành Desktop: `Segoe UI` (Windows) / `SF Pro Text` (macOS) / `DejaVu Sans` (Linux) với các kích cỡ hỗ trợ số thẳng cột định nghĩa trong `typography.desktop.scale`.

---

## 4. Thành phần dùng chung và Kiến trúc thông tin độc lập

### Dùng chung nền tảng cấp thấp
- **Web (`v1.css` + `tokens.css`):** nút bấm, ô nhập liệu, huy hiệu trạng thái, thẻ có viền, thanh tiến trình, biểu đồ cột phân tích SVG (`v1-reports.js`), trạng thái trống, hộp thông báo nổi bật (callouts), hộp thoại (modals), và tài nguyên thương hiệu (`/assets/brand/*.svg`).
- **Extension (`tokens.css`):** `.ogk-brand`, `.ogk-card`, `.ogk-badge-*`, `.ogk-btn-*`, `.ogk-callout`, `.ogk-empty`.
- **Ứng dụng đồng hành Windows (`agent/ui_theme.py`):** `make_card`, `make_button`, `set_button_enabled`, `StatusPill`, `QuotaProgressBar`, `draw_brand_shield`, `apply_brand_icon`, `configure_ttk_styles`.

### Giữ bố cục chuyên biệt theo vai trò
- **Không** nhúng thanh bên phụ huynh hay biểu mẫu quản trị chính sách vào cổng của con (`child-app/`), popup của extension (`notices.html`), hoặc ứng dụng khay hệ thống Windows (`child_tray.py`).
- Giữ nội dung liên quan đến bảo mật chính xác trên mọi bề mặt (ví dụ: xác minh chứng chỉ SHA-256 khi đăng ký thiết bị, hiển thị trung thực trạng thái thực thi ngoại tuyến/hết hạn, và không bao giờ hiển thị dữ liệu đo đạc bị thiếu thành `0 phút` đã xác nhận).

---

## 5. Cập nhật token, thuật ngữ hoặc tài nguyên thương hiệu

1. Chỉnh sửa `design-system/tokens.json`, `design-system/terminology.json`, hoặc `design-system/brand/*.svg`.
2. Chạy `python design-system/generate.py`.
3. Xác minh kiểm tra độ lệch đạt yêu cầu: `python design-system/generate.py --check`.
4. Chạy các bộ kiểm thử hồi quy:
   - `pytest backend/tests/test_design_system.py backend/tests/test_v1_dashboards.py backend/tests/test_companion_ui.py`
   - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`
5. Kiểm tra trực quan bản dựng của Web Phụ huynh, Web Con, Browser Extension (`blocked.html`, `notices.html`), và Ứng dụng đồng hành Tkinter ở mức phóng 100%.
6. Cổng đóng gói: `packaging/build-windows.ps1` tự động chạy `python design-system/generate.py --check` trước khi gọi PyInstaller để `OGK-Agent.exe` không thể được biên dịch với token cũ.

---

## 6. Nguyên tắc UI/UX và nội dung dài hạn

1. **Tiêu đề và nhãn phải tự diễn đạt rõ nghĩa:** Ưu tiên tiêu đề rõ ràng, bố cục trực quan và nhãn hành động chính xác thay vì các đoạn giải thích dài dòng hoặc phụ đề nút chỉ lặp lại điều đã thấy rõ.
2. **Không lặp lại thông tin đã hiển thị:** Tránh nhắc lại cùng một tên thiết bị, huy hiệu hồ sơ, trạng thái trực tuyến hay quy tắc trường nhập liệu trên bộ chọn thanh trên cùng, tiêu đề trang, bộ lọc, thẻ và hộp thoại.
3. **Ưu tiên thông tin hướng tới phụ huynh:** Các màn hình mặc định làm nổi bật quyết định hằng ngày (thời gian đã dùng, hạn mức còn lại, tên ứng dụng thân thiện, thay đổi chính sách cụ thể) thay vì siêu dữ liệu kỹ thuật.
4. **Hiển thị chi tiết kỹ thuật theo cấp độ (progressive disclosure):** Đưa tên tệp thực thi, mã băm SHA-256, device ID, phiên bản chính sách nội bộ, địa chỉ IP, số lượng DNS thô và JSON kiểm toán vào các mục mở rộng gọn gàng hoặc ngăn kéo chi tiết, vẫn dễ truy cập khi cần khắc phục sự cố và minh bạch.
5. **Bảo toàn cảnh báo có ý nghĩa và thông tin quyền riêng tư:** Không bao giờ ẩn kiểm tra hợp lệ đầu vào, xác minh bảo mật, cam kết quyền riêng tư, đảm bảo trạng thái chờ xóa ngoại tuyến, giải thích thứ tự ưu tiên chính sách hay xác nhận hành động mang tính hủy dữ liệu.
6. **Dùng thuật ngữ và định dạng nhất quán:** Tái sử dụng token và từ vựng chuẩn từ `design-system/tokens.json` và `design-system/terminology.json` (`Yêu cầu của con`, `Hồ sơ của con`, `Trang web`, `Trực tuyến` / `Ngoại tuyến`, `Cho phép` / `Chặn` / `Cần xin phép`, `Đã áp dụng` / `Chờ đồng bộ`) cùng bộ định dạng thời lượng (`X giờ Y phút`) và ngày kiểu Việt Nam (`dd/mm/yyyy`) dùng chung với quy tắc làm tròn nhất quán.
7. **Sự tối giản về thị giác không bao giờ được đánh đổi tính đúng đắn chức năng:** Không bao giờ âm thầm bỏ qua dữ liệu lịch sử, gộp các định danh tệp thực thi không chắc chắn, che giấu trạng thái kết nối/đồng bộ, hay làm suy yếu bảo mật và khả năng tiếp cận (nhãn ARIA, tiêu điểm bàn phím, dấu hiệu trạng thái không chỉ dựa vào màu sắc) chỉ để màn hình trông gọn hơn.
