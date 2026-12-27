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

    if info.get('installer_exe_available'):
        exe_size = esc(_format_size(info['installer_exe_size_bytes']))
        exe_name = esc(info['installer_exe_filename'])
        exe_sha = esc(info['installer_exe_sha256'])
        zip_fallback = ''
        if info['installer_available']:
            zip_size = esc(_format_size(info['installer_size_bytes']))
            zip_fallback = f'<a class="nav-link" href="/kids/agent-windows.zip" download="OGK-Agent-Windows.zip">Bản ZIP dự phòng ({zip_size})</a>'
        installer_block = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-setup.exe" download="{exe_name}">
            Tải trình cài đặt Windows ({exe_size})
          </a>
          {zip_fallback}
        </div>
        <div class="kids-verify-box">
          <p class="kids-hash-line"><strong>SHA-256 ({exe_name}):</strong> <code>{exe_sha}</code></p>
          <details class="tech-details" style="margin-top:8px;">
            <summary>Kiểm tra mã băm thủ công bằng PowerShell (nâng cao)</summary>
            <pre class="kids-code"><code>(Get-FileHash .\\{exe_name} -Algorithm SHA256).Hash</code></pre>
          </details>
        </div>
        """
    elif info['installer_available']:
        size_label = esc(_format_size(info['installer_size_bytes']))
        inst_sha = esc(info['installer_sha256'])
        installer_block = f"""
        <div class="kids-action-row">
          <a class="kids-download-btn" href="/kids/agent-windows.zip" download="OGK-Agent-Windows.zip">
            Tải OGK-Agent ({size_label})
          </a>
        </div>
        <div class="kids-verify-box">
          <p class="kids-hash-line"><strong>SHA-256 bộ cài:</strong> <code>{inst_sha}</code></p>
          <details class="tech-details" style="margin-top:8px;">
            <summary>Kiểm tra mã băm thủ công bằng PowerShell (nâng cao)</summary>
            <pre class="kids-code"><code>(Get-FileHash .\\OGK-Agent-Windows.zip -Algorithm SHA256).Hash</code></pre>
          </details>
        </div>
        """
    else:
        installer_block = """
        <div class="kids-notice-warn">
          <p class="muted">Chưa có tệp <code>OGK-Agent-Windows.zip</code> trên máy chủ LAN.</p>
        </div>
        """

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
            Tải public-trust.zip
          </a>
          <a class="nav-link" href="/kids/SHA256SUMS.txt">SHA256SUMS.txt</a>
        </div>
        <div class="kids-verify-box">
          {safety_line}
          <p class="kids-hash-line"><strong>Vân tay chứng chỉ máy chủ đầy đủ (SHA-256):</strong> <code>{fp}</code></p>
          <details class="tech-details" style="margin-top:8px;">
            <summary>Thông tin xác thực nâng cao</summary>
            <p class="kids-hash-line"><strong>Mã ghim chứng chỉ:</strong> <code>{pins}</code></p>
            <p class="kids-hash-line"><strong>Mã khóa xác thực quy tắc:</strong> <code>{key_ids}</code></p>
          </details>
        </div>
        """
    else:
        trust_block = """
        <div class="kids-notice-warn">
          <p class="muted">Chưa cấu hình gói tin cậy TLS trên máy chủ.</p>
        </div>
        """

    return f"""<!doctype html>
<html lang="vi" data-mmt-dashboard="child">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>OpenGuard Kids — Cài đặt máy con</title>
  <link rel="stylesheet" href="/assets/v1.css">
</head>
<body class="kids-setup-body">
  <header class="app-header">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">
        <img src="/assets/brand/logo-shield.svg" width="28" height="28" alt="">
      </span>
      <h1>Cài đặt OGK-Agent</h1>
    </div>
    <div class="toolbar">
      <a class="nav-link" href="/child/">Góc của con</a>
    </div>
  </header>

  <main class="kids-setup-main">
    <section class="kids-trust-callout" aria-label="Xác thực TLS ban đầu">
      <p style="margin:0;"><strong>Xác thực TLS ban đầu:</strong> Đối chiếu SHA-256 bộ cài và vân tay chứng chỉ với màn hình phụ huynh trước khi chạy.</p>
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">1</span>
        <h2>Tải OGK-Agent cho Windows</h2>
      </div>
      {installer_block}
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">2</span>
        <h2>Tải gói tin cậy (public-trust.zip)</h2>
      </div>
      {trust_block}
    </section>

    <section class="kids-step-card">
      <div class="kids-step-head">
        <span class="step-badge" aria-hidden="true">3</span>
        <h2>Chạy trình cài đặt trên máy Windows của con</h2>
      </div>
      <p class="kids-hash-line">Chạy tệp <code>OGK-Agent-Setup.exe</code> (hoặc giải nén ZIP và chạy <code>CaiDat_MayCon.bat</code> nếu dùng bản dự phòng) với quyền Quản trị viên. Trình cài đặt sẽ tự sao chép vào thư mục bảo vệ <code>C:\\Program Files\\OGK-Agent</code> rồi mở trình hướng dẫn 4 bước.</p>
      <p class="kids-hash-line">Máy chủ: <code>{api_url}</code></p>
      {('<div class="kids-action-row" style="margin-top:10px;"><a class="nav-link" href="/kids/extension.zip" download="OGK-Browser-Extension.zip">Tải riêng Tiện ích Trình duyệt (ZIP)</a></div>' if info.get('extension_available') else '')}
    </section>
  </main>
</body>
</html>
"""


@app.get('/', response_class=HTMLResponse)
def kids_download_page(request: Request):
    info = binding.build_binding_info(request.url)
    response = HTMLResponse(_render_kids_html(info))
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@app.get('/public-trust.zip')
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
        content=payload,
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{binding.PUBLIC_TRUST_ZIP_NAME}"',
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.get('/agent-windows.zip')
def download_agent_windows_zip():
    installer = binding.load_installer_package()
    if not installer.get('available'):
        raise HTTPException(404, 'Windows agent package is not staged on this server')
    return FileResponse(
        path=installer['path'],
        media_type='application/zip',
        filename=binding.INSTALLER_DOWNLOAD_NAME,
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.get('/agent-setup.exe')
def download_agent_setup_exe():
    installer_exe = binding.load_installer_exe_package()
    if not installer_exe.get('available'):
        raise HTTPException(404, 'Windows setup installer executable is not staged on this server')
    return FileResponse(
        path=installer_exe['path'],
        media_type='application/vnd.microsoft.portable-executable',
        filename=installer_exe['filename'],
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.get('/extension.zip')
def download_extension_zip():
    payload = binding.build_extension_zip()
    if payload is None:
        raise HTTPException(404, 'Browser extension bundle is not available on this server')
    return Response(
        content=payload,
        media_type='application/zip',
        headers={
            'Content-Disposition': f'attachment; filename="{binding.EXTENSION_ZIP_DOWNLOAD_NAME}"',
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.get('/SHA256SUMS.txt', response_class=PlainTextResponse)
def download_checksums(request: Request):
    try:
        trust = binding.load_public_trust()
    except ValueError as exc:
        raise HTTPException(503, f'Public trust bundle invalid: {exc}') from exc
    installer = binding.load_installer_package()
    installer_exe = binding.load_installer_exe_package()
    urls = binding.resolve_lan_urls(request.url, trust['san_hosts'] if trust else None)
    text = binding.build_checksums_text(trust, installer, urls, installer_exe=installer_exe)
    return PlainTextResponse(
        content=text,
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )
