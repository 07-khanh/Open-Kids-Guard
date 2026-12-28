"""LAN child-device download and trust-verification page mounted at /kids."""
from __future__ import annotations

import html

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

from .services import binding

app = FastAPI(title='OpenGuard Kids LAN Setup', version='1.0.0', docs_url=None, redoc_url=None, openapi_url=None)


def _format_size(size_bytes: int | None) -> str:
    if not size_bytes or size_bytes <= 0:
        return ''
    if size_bytes >= 1024 * 1024:
        return f'{size_bytes / (1024 * 1024):.1f} MB'
    if size_bytes >= 1024:
        return f'{size_bytes / 1024:.1f} KB'
    return f'{size_bytes} B'


def _format_safety_code(fingerprint: str | None) -> str:
    hex_chars = ''.join(ch for ch in str(fingerprint or '').upper() if ch in '0123456789ABCDEF')
    if len(hex_chars) < 8:
        return ''
    prefix = hex_chars[:16]
    return ' · '.join(prefix[i:i + 4] for i in range(0, len(prefix), 4))


def _render_kids_html(info: dict) -> str:
    esc = html.escape
    api_url = esc(info['server_api_url'])
    has_exe = bool(info.get('installer_exe_available'))
    has_zip = bool(info.get('installer_available'))
    has_ext = bool(info.get('extension_available'))

    if has_exe:
        variants = list(info.get('installer_exe_variants') or [])
        by_arch = {v.get('arch'): v for v in variants if v.get('arch')}
        x64_var = by_arch.get('x64')
        arm64_var = by_arch.get('arm64')
        exe_size = esc(_format_size(info['installer_exe_size_bytes']))
        exe_name = esc(info['installer_exe_filename'])
        exe_sha = esc(info['installer_exe_sha256'])
        exe_arch = info.get('installer_exe_arch') or binding.detect_installer_arch(info['installer_exe_filename'])

        if x64_var and arm64_var:
            x64_size = esc(_format_size(x64_var['size_bytes']))
            x64_name = esc(x64_var['filename'])
            arm_size = esc(_format_size(arm64_var['size_bytes']))
            arm_name = esc(arm64_var['filename'])
            primary_download = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-setup.exe" download="{x64_name}">
            Tải bản Windows 64-bit (x64 · {x64_size})
          </a>
          <a class="kids-download-btn secondary" href="/kids/agent-setup-arm64.exe" download="{arm_name}">
            Tải bản Windows ARM64 ({arm_size})
          </a>
        </div>
        <p class="muted" style="margin:0 0 8px;">Chọn <strong>Windows 64-bit (x64)</strong> cho hầu hết máy tính dùng chip Intel/AMD. Chỉ chọn <strong>Windows ARM64</strong> cho máy tính hoặc máy ảo dùng chip ARM64 (ví dụ Surface Pro X, UTM trên Apple Silicon).</p>
        """
            advanced_installer_rows = []
            for v in (x64_var, arm64_var):
                v_name = esc(v['filename'])
                v_sha = esc(v['sha256'])
                advanced_installer_rows.append(
                    f'<p class="kids-hash-line"><strong>SHA-256 ({v_name}):</strong> <code>{v_sha}</code></p>'
                )
            advanced_installer_rows.append(
                f'<pre class="kids-code"><code>(Get-FileHash .\\{x64_name} -Algorithm SHA256).Hash</code></pre>'
            )
        elif exe_arch == 'arm64':
            primary_download = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-setup.exe" download="{exe_name}">
            Tải trình cài đặt Windows ARM64 ({exe_size})
          </a>
        </div>
        <div class="kids-notice-warn" style="margin:0 0 8px;">
          <p class="muted" style="margin:0;"><strong>Lưu ý kiến trúc (Windows ARM64):</strong> Tệp <code>{exe_name}</code> chỉ dành cho máy tính hoặc máy ảo Windows dùng chip ARM64 — <strong>không phải</strong> bản phổ thông cho máy tính Windows Intel/AMD (x64). Nhấn đúp tệp vừa tải để cài đặt trên máy Windows ARM64.</p>
        </div>
        """
            advanced_installer_rows = [
                f'<p class="kids-hash-line"><strong>SHA-256 ({exe_name}):</strong> <code>{exe_sha}</code></p>',
                f'<pre class="kids-code"><code>(Get-FileHash .\\{exe_name} -Algorithm SHA256).Hash</code></pre>',
            ]
        elif exe_arch == 'x64':
            primary_download = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-setup.exe" download="{exe_name}">
            Tải trình cài đặt Windows 64-bit (x64 · {exe_size})
          </a>
        </div>
        <p class="muted" style="margin:0 0 8px;">Dành cho máy tính Windows 64-bit dùng chip Intel/AMD (phổ biến trên hầu hết máy tính Windows) — nhấn đúp tệp <code>{exe_name}</code> để cài đặt.</p>
        """
            advanced_installer_rows = [
                f'<p class="kids-hash-line"><strong>SHA-256 ({exe_name}):</strong> <code>{exe_sha}</code></p>',
                f'<pre class="kids-code"><code>(Get-FileHash .\\{exe_name} -Algorithm SHA256).Hash</code></pre>',
            ]
        else:
            primary_download = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-setup.exe" download="{exe_name}">
            Tải trình cài đặt Windows ({exe_size})
          </a>
        </div>
        <p class="muted" style="margin:0 0 8px;">Nhấn đúp tệp <code>{exe_name}</code> để cài đặt (kiểm tra máy tính dùng kiến trúc x64 hay ARM64 phù hợp với tệp cài đặt).</p>
        """
            advanced_installer_rows = [
                f'<p class="kids-hash-line"><strong>SHA-256 ({exe_name}):</strong> <code>{exe_sha}</code></p>',
                f'<pre class="kids-code"><code>(Get-FileHash .\\{exe_name} -Algorithm SHA256).Hash</code></pre>',
            ]
        if has_zip:
            zip_size = esc(_format_size(info['installer_size_bytes']))
            zip_sha = esc(info['installer_sha256'])
            advanced_installer_rows.append(
                f'<p class="kids-hash-line" style="margin-top:8px;"><strong>Bản ZIP dự phòng:</strong> '
                f'<a class="nav-link" href="/kids/agent-windows.zip" download="OGK-Agent-Windows.zip">Tải OGK-Agent-Windows.zip ({zip_size})</a></p>'
                f'<p class="kids-hash-line"><strong>SHA-256 (ZIP):</strong> <code>{zip_sha}</code></p>'
            )
    elif has_zip:
        size_label = esc(_format_size(info['installer_size_bytes']))
        inst_sha = esc(info['installer_sha256'])
        primary_download = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-windows.zip" download="OGK-Agent-Windows.zip">
            Tải OGK-Agent cho Windows ({size_label})
          </a>
        </div>
        <p class="muted" style="margin:0 0 8px;">Giải nén tệp ZIP rồi nhấn đúp <code>CaiDat_MayCon.bat</code> với quyền Quản trị viên.</p>
        """
        advanced_installer_rows = [
            f'<p class="kids-hash-line"><strong>SHA-256 bộ cài:</strong> <code>{inst_sha}</code></p>',
            '<pre class="kids-code"><code>(Get-FileHash .\\OGK-Agent-Windows.zip -Algorithm SHA256).Hash</code></pre>',
        ]
    else:
        primary_download = """
        <div class="kids-notice-warn">
          <p class="muted" style="margin:0;">Chưa có bộ cài OpenGuard Kids Agent trên Máy chủ Gia đình.</p>
        </div>
        """
        advanced_installer_rows = []

    if info['trust_configured']:
        fp = esc(info['certificate_fingerprint'])
        safety_code = esc(_format_safety_code(info['certificate_fingerprint']))
        pins = esc(', '.join(info['tls_pins']))
        key_ids = esc(', '.join(info['signing_key_ids']))
        safety_line = (
            f'<p class="kids-hash-line"><strong>Mã đối chiếu nhanh:</strong> '
            f'<code class="binding-safety-code">{safety_code}</code></p>'
            if safety_code else ''
        )
        trust_block = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn secondary" href="/kids/public-trust.zip" download="public-trust.zip">
            Tải gói tin cậy gia đình (public-trust.zip)
          </a>
        </div>
        <p class="muted" style="margin:0 0 10px;">Cần thiết khi thiết lập lần đầu để máy con xác thực đúng Máy chủ Gia đình (chỉ chứa chứng chỉ công khai, không chứa khóa bí mật).</p>
        <div class="kids-verify-box">
          {safety_line}
          <p class="kids-hash-line"><strong>Vân tay chứng chỉ máy chủ đầy đủ (SHA-256):</strong> <code>{fp}</code></p>
        </div>
        """
        advanced_trust_rows = [
            '<p class="kids-hash-line"><strong>Tệp tổng hợp mã băm:</strong> <a class="nav-link" href="/kids/SHA256SUMS.txt">SHA256SUMS.txt</a></p>',
            f'<p class="kids-hash-line"><strong>Địa chỉ API máy chủ:</strong> <code>{api_url}</code></p>',
            f'<p class="kids-hash-line"><strong>Mã ghim chứng chỉ (SPKI):</strong> <code>{pins}</code></p>',
            f'<p class="kids-hash-line"><strong>Mã khóa xác thực quy tắc:</strong> <code>{key_ids}</code></p>',
        ]
    else:
        trust_block = """
        <div class="kids-notice-warn">
          <p class="muted" style="margin:0;">Chưa cấu hình gói tin cậy TLS trên Máy chủ Gia đình.</p>
        </div>
        """
        advanced_trust_rows = [
            f'<p class="kids-hash-line"><strong>Địa chỉ API máy chủ:</strong> <code>{api_url}</code></p>',
        ]

    extension_section = ''
    if has_ext:
        extension_section = """
    <section id="extension" class="kids-step-card kids-ext-card" aria-label="Cài đặt Tiện ích Trình duyệt">
      <div class="kids-step-head">
        <span class="step-badge step-badge-soft" aria-hidden="true">★</span>
        <div>
          <h2>Tiện ích Trình duyệt (Chrome / Microsoft Edge)</h2>
          <p class="muted" style="margin:2px 0 0;">Đã được đóng gói sẵn cùng OpenGuard Kids Agent — không cần tải hay giải nén lại khi máy con đã cài Agent.</p>
        </div>
      </div>
      <ol class="kids-simple-list">
        <li>Trên máy tính của con, mở <strong>Hướng dẫn Cài đặt Tiện ích Trình duyệt</strong> trong Start Menu và nhấn <strong>Mở thư mục tiện ích</strong> (nằm sẵn tại <code>C:\\Program Files\\OGK-Agent\\extension</code>).</li>
        <li>Mở <code>edge://extensions</code> (Microsoft Edge) hoặc <code>chrome://extensions</code> (Google Chrome) và bật <strong>Developer mode</strong> (Chế độ nhà phát triển).</li>
        <li>Nhấn <strong>Load unpacked</strong> (Tải tiện ích đã giải nén) và chọn đúng thư mục có tệp <code>manifest.json</code>.</li>
        <li>Mở <a href="/child/">Góc của con</a> bằng mã PIN thiết bị, nhấn <strong>Tiện ích</strong> và xác nhận biểu tượng khiên chuyển nhãn xanh <strong>Đang bảo vệ</strong>.</li>
      </ol>
      <div class="kids-action-row" style="margin-top:10px;">
        <a class="nav-link" href="/child/">Mở Góc của con để kết nối</a>
        <a class="kids-download-btn secondary" href="/kids/extension.zip" download="OGK-Browser-Extension.zip">
          Tải tệp ZIP dự phòng (OGK-Browser-Extension.zip)
        </a>
      </div>
      <p class="muted" style="margin:6px 0 0;font-size:13px;">Lưu ý: Tiện ích chỉ kết nối HTTPS khi chứng chỉ gia đình đã được cài đặt tin cậy trên Windows (trong Trợ lý Thiết lập hoặc Hướng dẫn Tiện ích). Bảo vệ cốt lõi của Agent luôn chạy độc lập.</p>
    </section>
        """

    advanced_html = '\n'.join(advanced_installer_rows + advanced_trust_rows)
    ext_nav_link = '<a class="nav-link" href="#extension">Tiện ích trình duyệt</a>' if has_ext else ''

    return f"""<!doctype html>
<html lang="vi" data-mmt-dashboard="child">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>OpenGuard Kids — Cài đặt máy tính của con</title>
  <link rel="stylesheet" href="/assets/v1.css">
</head>
<body class="kids-setup-body">
  <header class="app-header">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">
        <img src="/assets/brand/logo-shield.svg" width="28" height="28" alt="">
      </span>
      <h1>Cài đặt máy tính của con</h1>
    </div>
    <div class="toolbar">
      {ext_nav_link}
      <a class="nav-link" href="/child/">Góc của con</a>
    </div>
  </header>

  <main class="kids-setup-main">
    <section class="kids-trust-callout" aria-label="Xác thực TLS ban đầu">
      <p style="margin:0 0 6px;"><strong>Vì sao trình duyệt hiện cảnh báo bảo mật ở lần mở đầu tiên?</strong> Máy chủ Gia đình chạy trong mạng nội bộ bằng chứng chỉ HTTPS riêng của gia đình nên trình duyệt chưa biết sẵn máy chủ này.</p>
      <p style="margin:0;"><strong>Cách xác thực an toàn (Xác thực TLS ban đầu):</strong> Đối chiếu <strong>Mã đối chiếu nhanh</strong> và vân tay <strong>SHA-256</strong> ở Bước 2 với màn hình Bảng điều khiển Phụ huynh trước khi chạy bộ cài. Sau khi hoàn tất bước <em>Tin cậy chứng chỉ gia đình</em> trong Trợ lý Thiết lập, kết nối HTTPS trên máy con sẽ được xác thực tự động.</p>
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">1</span>
        <div>
          <h2>Tải OpenGuard Kids Agent cho Windows</h2>
          <p class="muted" style="margin:2px 0 0;">Ứng dụng bảo vệ thời gian sử dụng và lọc trang web trên máy tính của con.</p>
        </div>
      </div>
      {primary_download}
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">2</span>
        <div>
          <h2>Tải gói tin cậy gia đình &amp; đối chiếu chứng chỉ</h2>
          <p class="muted" style="margin:2px 0 0;">Giúp máy con nhận diện và mã hóa kết nối HTTPS với đúng Máy chủ Gia đình.</p>
        </div>
      </div>
      {trust_block}
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">3</span>
        <div>
          <h2>Cài đặt &amp; ghép đôi máy tính của con</h2>
          <p class="muted" style="margin:2px 0 0;">Thực hiện trên máy tính Windows của con với quyền Quản trị viên.</p>
        </div>
      </div>
      <ol class="kids-simple-list">
        <li>Mở tệp trình cài đặt vừa tải ở Bước 1 (chọn <strong>Yes</strong> khi Windows hỏi quyền Quản trị viên) để cài vào thư mục bảo vệ <code>C:\\Program Files\\OGK-Agent</code>.</li>
        <li>Sau khi cài đặt xong, Trợ lý Thiết lập 4 bước sẽ tự mở: chọn tệp <code>public-trust.zip</code>, đối chiếu vân tay chứng chỉ và nhập <strong>mã ghép đôi 8 ký tự</strong> từ Bảng điều khiển Phụ huynh.</li>
        <li>Xác nhận áp dụng quy tắc bảo vệ ban đầu trên Bảng điều khiển Phụ huynh và kiểm tra 5 hạng mục bảo vệ cốt lõi đạt trạng thái <strong>Đạt</strong>.</li>
      </ol>
    </section>

    {extension_section}

    <section class="kids-step-card kids-advanced-card">
      <details class="tech-details">
        <summary>Thông tin kỹ thuật, bản ZIP dự phòng &amp; kiểm tra SHA-256 nâng cao</summary>
        <div class="kids-advanced-body">
          {advanced_html}
        </div>
      </details>
    </section>
  </main>
</body>
</html>
"""


@app.api_route('/', methods=['GET', 'HEAD'], response_class=HTMLResponse)
def kids_download_page(request: Request):
    info = binding.build_binding_info(request.url)
    response = HTMLResponse(_render_kids_html(info))
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@app.api_route('/public-trust.zip', methods=['GET', 'HEAD'])
def download_public_trust_zip(request: Request):
    try:
        trust = binding.load_public_trust()
    except ValueError as exc:
        raise HTTPException(503, f'Public trust bundle invalid: {exc}') from exc
    if trust is None:
        raise HTTPException(404, 'Public trust bundle is not configured on this server')
    urls = binding.resolve_lan_urls(request.url, trust['san_hosts'])
    payload = binding.build_public_trust_zip(trust, urls)
    return Response(
        content=b'' if request.method == 'HEAD' else payload,
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{binding.PUBLIC_TRUST_ZIP_NAME}"',
            'Content-Length': str(len(payload)),
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.api_route('/agent-windows.zip', methods=['GET', 'HEAD'])
def download_agent_windows_zip(request: Request):
    installer = binding.load_installer_package(compute_hash=False)
    if not installer.get('available'):
        raise HTTPException(404, 'Windows agent package is not staged on this server')
    return FileResponse(
        path=installer['path'],
        media_type='application/zip',
        filename=binding.INSTALLER_DOWNLOAD_NAME,
        stat_result=installer['stat_result'],
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.api_route('/agent-setup.exe', methods=['GET', 'HEAD'])
def download_agent_setup_exe(request: Request):
    installer_exe = binding.load_installer_exe_package(compute_hash=False)
    if not installer_exe.get('available'):
        raise HTTPException(404, 'Windows setup installer executable is not staged on this server')
    return FileResponse(
        path=installer_exe['path'],
        media_type='application/vnd.microsoft.portable-executable',
        filename=installer_exe['filename'],
        stat_result=installer_exe['stat_result'],
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.api_route('/agent-setup-{arch}.exe', methods=['GET', 'HEAD'])
def download_agent_setup_exe_arch(arch: str, request: Request):
    if arch not in {'x64', 'arm64'}:
        raise HTTPException(404, 'Unsupported Windows installer architecture')
    installer_exe = binding.load_installer_exe_package(arch=arch, compute_hash=False)
    if not installer_exe.get('available'):
        raise HTTPException(404, f'Windows {arch} installer executable is not staged on this server')
    return FileResponse(
        path=installer_exe['path'],
        media_type='application/vnd.microsoft.portable-executable',
        filename=installer_exe['filename'],
        stat_result=installer_exe['stat_result'],
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.api_route('/extension.zip', methods=['GET', 'HEAD'])
def download_extension_zip(request: Request):
    payload = binding.build_extension_zip()
    if payload is None:
        raise HTTPException(404, 'Browser extension bundle is not available on this server')
    return Response(
        content=b'' if request.method == 'HEAD' else payload,
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{binding.EXTENSION_ZIP_DOWNLOAD_NAME}"',
            'Content-Length': str(len(payload)),
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.api_route('/SHA256SUMS.txt', methods=['GET', 'HEAD'], response_class=PlainTextResponse)
def download_checksums(request: Request):
    try:
        trust = binding.load_public_trust()
    except ValueError as exc:
        raise HTTPException(503, f'Public trust bundle invalid: {exc}') from exc
    installer = binding.load_installer_package()
    installer_exe_variants = binding.load_installer_exe_variants()
    installer_exe = next((v for v in installer_exe_variants if v.get('arch') == 'x64'), None) or (
        installer_exe_variants[0] if installer_exe_variants else {'available': False}
    )
    urls = binding.resolve_lan_urls(request.url, trust['san_hosts'] if trust else None)
    text = binding.build_checksums_text(
        trust,
        installer,
        urls,
        installer_exe=installer_exe,
        installer_exe_variants=installer_exe_variants,
    )
    encoded = text.encode('utf-8')
    return PlainTextResponse(
        content='' if request.method == 'HEAD' else text,
        headers={
            'Content-Length': str(len(encoded)),
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )
