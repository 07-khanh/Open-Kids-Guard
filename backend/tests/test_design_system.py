"""Automated verification for the centralized OpenGuard Kids Design System.

Verifies:
1. Canonical sources in design-system/ match all 13 generated outputs (--check).
2. Stale generated files are detected and fail --check with exit code 1.
3. Changing a canonical token in tokens.json and regenerating propagates
   consistently across Web CSS, Web SVG brand assets, Browser Extension CSS/JS/PNGs,
   and Windows Tkinter Companion Python constants.
4. Generated text files include explicit DO NOT EDIT MANUALLY headers.
5. Migrated extension and Tkinter UI modules do not reintroduce hardcoded hex colors.
6. Windows packaging (bundle_check, windows-agent.spec, pure-ASCII build-windows.ps1)
   includes agent.design_tokens and enforces design-system staleness checking.
7. Backend static asset mount serves tokens.css, ogk-terminology.js, and brand SVGs
   with no-store cache headers.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from agent import bundle_check, design_tokens, ui_theme
from backend.app.main import app


ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "design-system" / "generate.py"


def _load_generator():
    spec = importlib.util.spec_from_file_location("ogk_design_generator", GENERATOR)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_generated_design_system_assets_are_up_to_date():
    proc = subprocess.run(
        [sys.executable, str(GENERATOR), "--check"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Design system assets are stale:\n{proc.stdout}\n{proc.stderr}"
    assert "up to date" in proc.stdout


def test_staleness_check_detects_modified_generated_file_and_token_propagates_across_all_platforms(tmp_path: Path):
    # Copy canonical sources into an isolated temp workspace.
    shutil.copytree(ROOT / "design-system", tmp_path / "design-system")

    gen = _load_generator()
    written = gen.sync_design_system(root=tmp_path, check=False)
    assert len(written) == 17
    assert gen.sync_design_system(root=tmp_path, check=True) == []

    # Verify generated Inno Setup installer BMP headers and exact dimensions (164x314 / 55x58).
    import struct
    for name, exp_w, exp_h in (
        ("installer-server-wizard.bmp", 164, 314),
        ("installer-agent-wizard.bmp", 164, 314),
        ("installer-server-small.bmp", 55, 58),
        ("installer-agent-small.bmp", 55, 58),
    ):
        raw = (tmp_path / "packaging/assets" / name).read_bytes()
        assert raw[:2] == b"BM"
        w, h = struct.unpack("<ii", raw[18:26])
        assert (w, h) == (exp_w, exp_h), f"{name}: got {(w, h)}"

    # 0. Windows CRLF line endings on generated text assets must still pass --check.
    web_tokens = tmp_path / "backend/app/assets/tokens.css"
    web_tokens.write_bytes(web_tokens.read_bytes().replace(b"\n", b"\r\n"))
    assert gen.sync_design_system(root=tmp_path, check=True) == []

    # 1. Corrupting any generated file must trigger staleness detection.
    web_tokens.write_text(web_tokens.read_text(encoding="utf-8") + "\n/* drift */\n", encoding="utf-8")
    stale = gen.sync_design_system(root=tmp_path, check=True)
    assert web_tokens in stale

    proc_stale = subprocess.run(
        [sys.executable, str(GENERATOR), "--root", str(tmp_path), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_stale.returncode == 1
    assert "backend/app/assets/tokens.css" in proc_stale.stderr

    # 2. Mutating a canonical token in tokens.json + terminology.json and regenerating
    #    must propagate consistently to Web CSS, Web SVG, Extension CSS/JS/PNG, and Tkinter Python.
    baseline_png = (tmp_path / "browser-extension/icons/icon-32.png").read_bytes()
    tokens_path = tmp_path / "design-system/tokens.json"
    tokens_data = json.loads(tokens_path.read_text(encoding="utf-8"))
    tokens_data["color"]["brand"]["primary"] = "#1E40AF"
    tokens_path.write_text(json.dumps(tokens_data, indent=2), encoding="utf-8")

    terms_path = tmp_path / "design-system/terminology.json"
    terms_data = json.loads(terms_path.read_text(encoding="utf-8"))
    terms_data["policySync"]["saveAndApplyAction"] = "Lưu quy tắc ngay"
    terms_path.write_text(json.dumps(terms_data, ensure_ascii=False, indent=2), encoding="utf-8")

    gen.sync_design_system(root=tmp_path, check=False)
    assert gen.sync_design_system(root=tmp_path, check=True) == []

    assert "--primary: #1E40AF;" in (tmp_path / "backend/app/assets/tokens.css").read_text(encoding="utf-8")
    assert "#1E40AF" in (tmp_path / "backend/app/assets/brand/logo-shield.svg").read_text(encoding="utf-8")
    assert "Lưu quy tắc ngay" in (tmp_path / "backend/app/assets/ogk-terminology.js").read_text(encoding="utf-8")
    assert "--primary: #1E40AF;" in (tmp_path / "browser-extension/tokens.css").read_text(encoding="utf-8")
    ext_js = (tmp_path / "browser-extension/ogk-design.js").read_text(encoding="utf-8")
    assert "#1E40AF" in ext_js and "Lưu quy tắc ngay" in ext_js
    updated_png = (tmp_path / "browser-extension/icons/icon-32.png").read_bytes()
    assert updated_png.startswith(b"\x89PNG\r\n\x1a\n")
    assert updated_png != baseline_png
    agent_py = (tmp_path / "agent/design_tokens.py").read_text(encoding="utf-8")
    assert '"primary": "#1E40AF"' in agent_py and "Lưu quy tắc ngay" in agent_py


def test_generated_text_files_carry_do_not_edit_banners_and_migrated_ui_avoids_hardcoded_hex():
    generated_text_files = [
        "backend/app/assets/tokens.css",
        "backend/app/assets/ogk-terminology.js",
        "backend/app/assets/brand/logo-shield.svg",
        "browser-extension/tokens.css",
        "browser-extension/ogk-design.js",
        "agent/design_tokens.py",
    ]
    for rel in generated_text_files:
        head = (ROOT / rel).read_text(encoding="utf-8")[:240]
        assert "DO NOT EDIT MANUALLY" in head, f"Missing generated banner in {rel}"

    # Migrated extension pages/stylesheets and Tkinter companion UI must consume tokens, not duplicate hex codes.
    migrated_files = [
        "agent/ui_theme.py",
        "agent/child_tray.py",
        "agent/notice_manager.py",
        "agent/setup_wizard.py",
        "browser-extension/blocked.css",
        "browser-extension/notices.css",
        "browser-extension/blocked.html",
        "browser-extension/notices.html",
    ]
    for rel in migrated_files:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert re.findall(r"#[0-9A-Fa-f]{6}\b", text) == [], f"Unexpected hardcoded hex in {rel}"

    # Desktop theme consumes generated agent.design_tokens directly.
    assert ui_theme.COLORS is design_tokens.COLORS


def test_windows_packaging_and_web_assets_include_design_system():
    assert "agent.design_tokens" in bundle_check.CORE_MODULES
    spec_src = (ROOT / "packaging/windows-agent.spec").read_text(encoding="utf-8")
    assert "'agent.design_tokens'" in spec_src

    build_ps1 = (ROOT / "packaging/build-windows.ps1").read_text(encoding="utf-8")
    build_ps1.encode("ascii")  # Packaging PowerShell scripts must remain pure ASCII.
    assert "design-system/generate.py --check" in build_ps1

    # Browser extension manifest registers generated shield icons.
    manifest = json.loads((ROOT / "browser-extension/manifest.json").read_text(encoding="utf-8"))
    for size in ("16", "32", "48", "128"):
        icon_rel = manifest["icons"][size]
        icon_path = ROOT / "browser-extension" / icon_rel
        assert icon_path.is_file(), f"Missing extension icon {icon_rel}"
        assert icon_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    # Web server serves generated CSS, JS terminology, and SVG brand assets with no-store.
    tokens = json.loads((ROOT / "design-system/tokens.json").read_text(encoding="utf-8"))
    primary_hex = tokens["color"]["brand"]["primary"]
    client = TestClient(app)
    for asset_path, expected_snippet in (
        ("/assets/tokens.css", f"--primary: {primary_hex};"),
        ("/assets/ogk-terminology.js", "OGK_TERMS"),
        ("/assets/brand/logo-shield.svg", "<svg"),
    ):
        resp = client.get(asset_path)
        assert resp.status_code == 200, asset_path
        assert "no-store" in resp.headers.get("cache-control", "")
        assert expected_snippet in resp.text


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = sorted([_relative_luminance(fg), _relative_luminance(bg)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_p2_11_wcag_aa_contrast_bundled_fonts_and_clean_user_terminology():
    tokens = json.loads((ROOT / "design-system/tokens.json").read_text(encoding="utf-8"))
    colors = tokens["color"]

    # 1. Core text and action tokens meet WCAG AA (>= 4.5:1) against their surfaces.
    pairs = [
        ("text.secondary on surface.canvas", colors["text"]["secondary"], colors["surface"]["canvas"]),
        ("text.secondary on surface.card", colors["text"]["secondary"], colors["surface"]["card"]),
        ("text.muted on surface.canvas", colors["text"]["muted"], colors["surface"]["canvas"]),
        ("text.muted on surface.card", colors["text"]["muted"], colors["surface"]["card"]),
        ("brand.primary on brand.primarySoft", colors["brand"]["primary"], colors["brand"]["primarySoft"]),
        ("text.onPrimary on brand.primary", colors["text"]["onPrimary"], colors["brand"]["primary"]),
        ("text.onPrimary on semantic.success.hover", colors["text"]["onPrimary"], colors["semantic"]["success"]["hover"]),
        ("text.onPrimary on semantic.warning.hover", colors["text"]["onPrimary"], colors["semantic"]["warning"]["hover"]),
    ]
    for label, fg, bg in pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, f"WCAG AA contrast failure for {label} ({fg} on {bg}): {ratio:.2f}:1"

    # 2. Local bundled fonts are imported by v1.css and referenced by typography.web.fontSans.
    v1_css = (ROOT / "backend/app/assets/v1.css").read_text(encoding="utf-8")
    assert "@import url('./fonts.css');" in v1_css
    assert "Plus Jakarta Sans" in tokens["typography"]["web"]["fontSans"]

    # 3. User-facing extension and child request copy avoids raw engineering/academic jargon and inconsistent pronouns.
    policy_eval = (ROOT / "browser-extension/policy_eval.js").read_text(encoding="utf-8")
    policy_eval_strings = "\n".join(re.findall(r'"[^"]*"', policy_eval))
    for forbidden in ("NT6", "DNS-over-HTTPS", "OGK-Agent", "Chưa có chính sách", "Chính sách đã hết hạn"):
        assert forbidden not in policy_eval_strings, f"Jargon {forbidden!r} leaked in browser-extension/policy_eval.js strings"

    request_submit = (ROOT / "child-app/request-submit.js").read_text(encoding="utf-8")
    assert "Nội dung bạn viết" not in request_submit
    assert "Nội dung con viết" in request_submit
