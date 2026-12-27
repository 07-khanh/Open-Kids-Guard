"""Actionable Vietnamese error translation for setup, enrollment, and maintenance.

Preserves redacted technical details via ``sanitize_diagnostic_text`` so parents
get clear recovery instructions without exposing secrets, pairing codes, PINs,
or bearer tokens.
"""
from __future__ import annotations

import ssl
from dataclasses import dataclass

import httpx

from agent.startup_diagnostics import sanitize_diagnostic_text


@dataclass(frozen=True)
class FriendlyError:
    title: str
    message: str
    action_hint: str
    technical_detail: str


def translate_error(exc: BaseException) -> FriendlyError:
    """Convert raw setup/enrollment exceptions into actionable Vietnamese guidance."""
    raw_detail = sanitize_diagnostic_text(f'{type(exc).__name__}: {exc}')
    lower = str(exc).lower()

    # Resumable enrollment specific errors
    if type(exc).__name__ == 'PendingPolicyError':
        return FriendlyError(
            title='Đang chờ phụ huynh áp dụng quy tắc ban đầu',
            message='Máy tính này đã ghép đôi thành công với máy chủ gia đình, nhưng phụ huynh chưa nhấn xác nhận bộ quy tắc đầu tiên.',
            action_hint=(
                'Mở Bảng điều khiển Phụ huynh và nhấn "Xác nhận & áp dụng quy tắc bảo vệ", '
                'sau đó quay lại đây nhấn "Thử nhận quy tắc lại" — KHÔNG cần tạo mã ghép đôi mới.'
            ),
            technical_detail=raw_detail,
        )
    if type(exc).__name__ == 'EnrollmentRevokedError':
        return FriendlyError(
            title='Phiên ghép đôi trước đó đã bị thu hồi',
            message='Thiết bị này đã bị gỡ kết nối hoặc ghép đôi lại trên máy chủ gia đình.',
            action_hint='Hãy tạo mã ghép đôi mới trên Bảng điều khiển Phụ huynh và nhập lại ở Bước 3.',
            technical_detail=raw_detail,
        )

    # TLS / Pinning / Trust verification errors
    if type(exc).__name__ == 'PinMismatch' or 'tls_pins' in lower or 'does not match any tls_pins' in lower:
        return FriendlyError(
            title='Chứng chỉ máy chủ không khớp mã ghim tin cậy',
            message='Kết nối đã tự động dừng lại để bảo vệ an toàn vì chứng chỉ máy chủ không trùng với gói tin cậy public-trust.zip.',
            action_hint='Tải lại public-trust.zip mới nhất từ trang /kids/ của máy chủ gia đình và đối chiếu lại vân tay SHA-256.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, ssl.SSLError) or 'certificate verify failed' in lower or 'hostname mismatch' in lower:
        return FriendlyError(
            title='Không xác thực được chứng chỉ HTTPS của máy chủ',
            message='Địa chỉ máy chủ hoặc chứng chỉ không khớp (có thể IP mạng LAN của máy phụ huynh vừa thay đổi).',
            action_hint='Kiểm tra lại địa chỉ HTTPS của máy chủ phụ huynh và đối chiếu với gói public-trust.zip mới nhất.',
            technical_detail=raw_detail,
        )
    if 'fingerprint' in lower or 'verify the server certificate' in lower:
        return FriendlyError(
            title='Cần xác nhận vân tay chứng chỉ SHA-256',
            message='Phụ huynh phải đối chiếu dấu vân tay SHA-256 trên máy con khớp với màn hình phụ huynh trước khi gửi mã ghép đôi.',
            action_hint='Quay lại Bước 2, đối chiếu Mã đối chiếu nhanh và vân tay SHA-256 đầy đủ rồi tích xác nhận.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, PermissionError) or 'administrator' in lower or 'unprotected path' in lower:
        return FriendlyError(
            title='Cần quyền Quản trị viên (Administrator)',
            message='Thao tác này yêu cầu quyền Quản trị viên Windows và thư mục cài đặt chuẩn C:\\Program Files\\OGK-Agent.',
            action_hint='Nhấp chuột phải vào trình cài đặt, chọn "Run as administrator" và xác nhận hộp thoại UAC.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, FileExistsError) or 'refusing implicit replacement' in lower:
        return FriendlyError(
            title='Máy tính này đã được ghép đôi trước đó',
            message='Hệ thống không tự ghi đè cấu hình đang tồn tại để bảo vệ dữ liệu và lịch sử sử dụng.',
            action_hint='Nếu muốn thiết lập lại, hãy dùng công cụ "Sửa chữa & Quản lý" (Ghép đôi lại) hoặc gỡ kết nối thiết bị cũ trước.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, FileNotFoundError):
        return FriendlyError(
            title='Không tìm thấy tệp gói tin cậy',
            message='Không tìm thấy tệp cert.pem hoặc trust.json tại đường dẫn đã chọn.',
            action_hint='Tải tệp public-trust.zip từ trang /kids/ của máy chủ gia đình rồi chọn lại ở Bước 1.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 401:
            return FriendlyError(
                title='Mã ghép đôi không đúng hoặc đã hết hạn',
                message='Mã ghép đôi 8 ký tự chỉ dùng một lần và có hiệu lực trong 10 phút.',
                action_hint='Kiểm tra lại mã vừa nhập hoặc nhấn "Tạo mã mới" trên Bảng điều khiển Phụ huynh.',
                technical_detail=raw_detail,
            )
        if code == 429:
            return FriendlyError(
                title='Thử sai quá nhiều lần',
                message='Máy chủ tạm khóa ghép đôi trong ít phút để chống dò mã.',
                action_hint='Vui lòng chờ vài phút rồi tạo mã ghép đôi mới trên Bảng điều khiển Phụ huynh.',
                technical_detail=raw_detail,
            )
        if code == 404:
            return FriendlyError(
                title='Không tìm thấy dữ liệu trên máy chủ',
                message='Máy chủ chưa có bộ quy tắc hoặc đường dẫn API không khớp.',
                action_hint='Đảm bảo URL máy chủ kết thúc bằng /api/v1 và phụ huynh đã áp dụng quy tắc ban đầu.',
                technical_detail=raw_detail,
            )
        return FriendlyError(
            title=f'Máy chủ trả về lỗi (HTTP {code})',
            message='Không thể hoàn tất yêu cầu với máy chủ gia đình.',
            action_hint='Kiểm tra máy chủ OpenGuard Kids trên máy phụ huynh đang chạy ổn định rồi thử lại.',
            technical_detail=raw_detail,
        )
    if isinstance(exc, (httpx.ConnectError, httpx.TimeoutException, ConnectionError, TimeoutError)):
        return FriendlyError(
            title='Không thể kết nối tới máy chủ gia đình',
            message='Không liên lạc được với máy tính phụ huynh trong mạng LAN.',
            action_hint=(
                'Kiểm tra: (1) Hai máy đang dùng chung mạng Wi-Fi/LAN gia đình, '
                '(2) Máy chủ OpenGuard Kids đang bật trên máy phụ huynh, và '
                '(3) Tường lửa Windows trên máy phụ huynh đã cho phép cổng 8008.'
            ),
            technical_detail=raw_detail,
        )
    if isinstance(exc, ValueError):
        return FriendlyError(
            title='Thông tin cấu hình chưa hợp lệ',
            message=sanitize_diagnostic_text(str(exc)),
            action_hint='Kiểm tra lại URL HTTPS, mã ghép đôi 8 ký tự hoặc mở phần Cài đặt mạng nâng cao.',
            technical_detail=raw_detail,
        )
    return FriendlyError(
        title='Đã xảy ra lỗi trong quá trình thiết lập',
        message='Không thể hoàn tất thao tác hiện tại.',
        action_hint='Kiểm tra kết nối mạng và xuất nhật ký chẩn đoán nếu lỗi vẫn tiếp diễn.',
        technical_detail=raw_detail,
    )
