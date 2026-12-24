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
    assert len(written) == 13
    assert gen.sync_design_system(root=tmp_path, check=True) == []

    # 1. Corrupting any generated file must trigger staleness detection.
    web_tokens = tmp_path / "backend/app/assets/tokens.css"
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
    client = TestClient(app)
    for asset_path, expected_snippet in (
        ("/assets/tokens.css", "--primary: #3B66F5;"),
        ("/assets/ogk-terminology.js", "OGK_TERMS"),
        ("/assets/brand/logo-shield.svg", "<svg"),
    ):
        resp = client.get(asset_path)
        assert resp.status_code == 200, asset_path
        assert "no-store" in resp.headers.get("cache-control", "")
        assert expected_snippet in resp.text
