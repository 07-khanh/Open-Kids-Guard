#!/usr/bin/env python3
"""Deterministic OpenGuard Kids design-system generator and staleness checker.

Reads canonical platform-independent sources under ``design-system/``:
  - design-system/tokens.json
  - design-system/terminology.json
  - design-system/brand/*.svg

Generates platform-specific representations with zero external dependencies:
  - backend/app/assets/tokens.css
  - backend/app/assets/ogk-terminology.js
  - backend/app/assets/brand/*.svg
  - browser-extension/tokens.css
  - browser-extension/ogk-design.js
  - browser-extension/icons/icon-{16,32,48,128}.png
  - agent/design_tokens.py

Usage:
  python design-system/generate.py          # regenerate all outputs
  python design-system/generate.py --check  # fail (exit 1) if any output is stale
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER_RE = re.compile(r"\{\{([a-zA-Z0-9_.]+)\}\}")

BRAND_SVGS = (
    "logo-shield.svg",
    "icon-clock.svg",
    "icon-shield-alert.svg",
    "icon-device.svg",
)

EXTENSION_ICON_SIZES = (16, 32, 48, 128)


def _lookup(data: dict[str, Any], dotted_path: str) -> Any:
    cur: Any = data
    for part in dotted_path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(f"Unknown token reference: {dotted_path!r}")
        cur = cur[part]
    return cur


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {hex_color!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _render_css_custom_properties(tokens: dict[str, Any]) -> str:
    c = tokens["color"]
    b = c["brand"]
    s = c["surface"]
    bd = c["border"]
    t = c["text"]
    sem = c["semantic"]
    v = c["viz"]
    web = tokens["typography"]["web"]
    sp = tokens["spacing"]
    rad = tokens["radius"]
    sh = tokens["shadow"]
    mo = tokens["motion"]
    lay = tokens["layout"]

    lines = [
        ":root {",
        "  color-scheme: light;",
        "",
        "  /* Brand tokens */",
        f"  --primary: {b['primary']};",
        f"  --primary-hover: {b['primaryHover']};",
        f"  --primary-soft: {b['primarySoft']};",
        f"  --primary-tint: {b['primaryTint']};",
        f"  --primary-border: {b['primaryBorder']};",
        f"  --primary-outline: {b['primaryOutline']};",
        f"  --amber: {b['accent']};",
        f"  --amber-soft: {b['accentSoft']};",
        f"  --amber-hover: {b['accentHover']};",
        "",
        "  /* Surface, border & text tokens */",
        f"  --bg-canvas: {s['canvas']};",
        f"  --bg-surface: {s['card']};",
        f"  --bg-subtle: {s['subtle']};",
        f"  --bg-accent: {s['accent']};",
        f"  --bg-disabled: {s['disabled']};",
        f"  --bg-danger-tint: {s['dangerTint']};",
        f"  --border: {bd['default']};",
        f"  --border-subtle: {bd['subtle']};",
        f"  --border-strong: {bd['strong']};",
        f"  --border-focus: {bd['focus']};",
        f"  --ink: {t['primary']};",
        f"  --ink-secondary: {t['secondary']};",
        f"  --ink-muted: {t['secondary']};",
        f"  --ink-caption: {t['muted']};",
        f"  --ink-on-primary: {t['onPrimary']};",
        f"  --ink-disabled: {t['disabled']};",
        f"  --toolbar-dark: {s['toolbarDark']};",
        "",
        "  /* Semantic status tokens (WCAG AA contrast) */",
        f"  --success: {sem['success']['base']};",
        f"  --success-hover: {sem['success']['hover']};",
        f"  --success-solid: {sem['success']['solid']};",
        f"  --success-bg: {sem['success']['bg']};",
        f"  --success-ink: {sem['success']['ink']};",
        f"  --success-border: {sem['success']['border']};",
        f"  --warning: {sem['warning']['base']};",
        f"  --warning-hover: {sem['warning']['hover']};",
        f"  --warning-solid: {sem['warning']['solid']};",
        f"  --warning-bg: {sem['warning']['bg']};",
        f"  --warning-ink: {sem['warning']['ink']};",
        f"  --warning-border: {sem['warning']['border']};",
        f"  --danger: {sem['danger']['base']};",
        f"  --danger-solid: {sem['danger']['solid']};",
        f"  --danger-solid-hover: {sem['danger']['solidHover']};",
        f"  --danger-bg: {sem['danger']['bg']};",
        f"  --danger-ink: {sem['danger']['ink']};",
        f"  --danger-border: {sem['danger']['border']};",
        f"  --neutral-bg: {sem['neutral']['bg']};",
        f"  --neutral-ink: {sem['neutral']['ink']};",
        f"  --neutral-border: {sem['neutral']['border']};",
        "",
        "  /* Data visualization tokens */",
        f"  --viz-blue: {v['primary']};",
        f"  --viz-yellow: {v['secondary']};",
        f"  --viz-green: {v['success']};",
        f"  --viz-cyan: {v['info']};",
        f"  --viz-danger: {v['danger']};",
        f"  --viz-track: {v['track']};",
        f"  --viz-grid: {v['grid']};",
        "",
        "  /* Typography */",
        f"  --font-sans: {web['fontSans']};",
        f"  --font-mono: {web['fontMono']};",
        f"  --text-base-size: {web['baseSizePx']}px;",
        f"  --text-base-leading: {web['baseLineHeightPx']}px;",
        f"  --text-child-base-size: {web['childBaseSizePx']}px;",
        "",
        "  /* Spacing scale (4px base) */",
        f"  --space-xs: {sp['xs']}px;",
        f"  --space-sm: {sp['sm']}px;",
        f"  --space-md: {sp['md']}px;",
        f"  --space-lg: {sp['lg']}px;",
        f"  --space-xl: {sp['xl']}px;",
        f"  --space-2xl: {sp['2xl']}px;",
        f"  --space-3xl: {sp['3xl']}px;",
        "",
        "  /* Border radii */",
        f"  --radius-sm: {rad['sm']}px;",
        f"  --radius-md: {rad['md']}px;",
        f"  --radius-lg: {rad['lg']}px;",
        f"  --radius-xl: {rad['xl']}px;",
        f"  --radius-pill: {rad['pill']}px;",
        "",
        "  /* Elevation */",
        f"  --shadow-sm: {sh['sm']};",
        f"  --shadow-card: {sh['card']};",
        f"  --shadow-md: {sh['card']};",
        f"  --shadow-card-hover: {sh['cardHover']};",
        f"  --shadow-toast: {sh['toast']};",
        f"  --shadow-modal: {sh['modal']};",
        "",
        "  /* Motion */",
        f"  --ease-standard: {mo['easeStandard']};",
        f"  --dur-fast: {mo['fastMs']}ms;",
        f"  --dur-normal: {mo['normalMs']}ms;",
        "",
        "  /* Responsive layout tokens */",
        f"  --layout-parent-max: {lay['parentMaxWidthPx']}px;",
        f"  --layout-child-max: {lay['childMaxWidthPx']}px;",
        f"  --layout-sidebar: {lay['sidebarWidthPx']}px;",
        f"  --layout-extension-popup: {lay['extensionPopupWidthPx']}px;",
        "}",
    ]
    return "\n".join(lines)


def render_web_tokens_css(tokens: dict[str, Any]) -> bytes:
    header = (
        "/* GENERATED FILE — DO NOT EDIT MANUALLY.\n"
        " * Source: design-system/tokens.json\n"
        " * Regenerate: python design-system/generate.py\n"
        " */\n"
    )
    return (header + _render_css_custom_properties(tokens) + "\n").encode("utf-8")


def render_extension_tokens_css(tokens: dict[str, Any]) -> bytes:
    header = (
        "/* GENERATED FILE — DO NOT EDIT MANUALLY.\n"
        " * Source: design-system/tokens.json\n"
        " * Regenerate: python design-system/generate.py\n"
        " * Packaged locally inside browser-extension/ for offline operation.\n"
        " */\n"
    )
    primitives = """
*, *::before, *::after {
  box-sizing: border-box;
}

[hidden] {
  display: none !important;
}

body {
  margin: 0;
  font-family: var(--font-sans);
  font-size: var(--text-base-size);
  line-height: var(--text-base-leading);
  color: var(--ink);
  background: var(--bg-canvas);
  -webkit-font-smoothing: antialiased;
}

.ogk-brand {
  display: inline-flex;
  align-items: center;
  gap: var(--space-sm);
}

.ogk-brand-icon {
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
  display: block;
}

.ogk-brand-name {
  font-weight: 700;
  color: var(--ink);
  letter-spacing: -0.01em;
}

.ogk-brand-sub {
  font-size: 11.5px;
  color: var(--ink-secondary);
}

.ogk-card {
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
}

.ogk-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 600;
  border: 1px solid transparent;
  line-height: 1.3;
}

.ogk-badge-primary {
  background: var(--primary-soft);
  color: var(--primary);
  border-color: var(--primary-outline);
}

.ogk-badge-success {
  background: var(--success-bg);
  color: var(--success-ink);
  border-color: var(--success-border);
}

.ogk-badge-warning {
  background: var(--warning-bg);
  color: var(--warning-ink);
  border-color: var(--warning-border);
}

.ogk-badge-danger {
  background: var(--danger-bg);
  color: var(--danger-ink);
  border-color: var(--danger-border);
}

.ogk-badge-neutral {
  background: var(--neutral-bg);
  color: var(--neutral-ink);
  border-color: var(--neutral-border);
}

.ogk-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 36px;
  padding: 8px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--ink);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  transition: background var(--dur-fast) var(--ease-standard),
    border-color var(--dur-fast) var(--ease-standard),
    color var(--dur-fast) var(--ease-standard);
}

.ogk-btn:hover {
  background: var(--bg-subtle);
  border-color: var(--border-strong);
}

.ogk-btn:focus-visible {
  outline: 2px solid var(--border-focus);
  outline-offset: 2px;
}

.ogk-btn-primary {
  background: var(--primary);
  border-color: var(--primary);
  color: var(--ink-on-primary);
}

.ogk-btn-primary:hover {
  background: var(--primary-hover);
  border-color: var(--primary-hover);
  color: var(--ink-on-primary);
}

.ogk-callout {
  padding: var(--space-md) var(--space-lg);
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-subtle);
  font-size: 13px;
  color: var(--ink);
}

.ogk-callout-info {
  background: var(--primary-tint);
  border-color: var(--primary-outline);
}

.ogk-callout-warning {
  background: var(--warning-bg);
  border-color: var(--warning-border);
  color: var(--warning-ink);
}

.ogk-empty {
  padding: var(--space-lg);
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  text-align: center;
  color: var(--ink-secondary);
  font-size: 12.5px;
}
"""
    return (header + _render_css_custom_properties(tokens) + "\n" + primitives).encode("utf-8")


def _resolved_extension_badges(tokens: dict[str, Any], terminology: dict[str, Any]) -> dict[str, dict[str, str]]:
    sem = tokens["color"]["semantic"]
    brand = tokens["color"]["brand"]
    tone_to_badge_color = {
        "success": sem["success"]["solid"],
        "warning": sem["warning"]["solid"],
        "danger": sem["danger"]["solid"],
        "primary": brand["primary"],
    }
    out: dict[str, dict[str, str]] = {}
    for key, spec in terminology["extension"]["badges"].items():
        tone = spec["tone"]
        out[key] = {
            "text": spec["text"],
            "tone": tone,
            "color": tone_to_badge_color.get(tone, brand["primary"]),
            "title": spec["title"],
            "label": spec["label"],
        }
    return out


def render_web_terminology_js(tokens: dict[str, Any], terminology: dict[str, Any]) -> bytes:
    header = (
        "// GENERATED FILE — DO NOT EDIT MANUALLY.\n"
        "// Source: design-system/tokens.json & design-system/terminology.json\n"
        "// Regenerate: python design-system/generate.py\n\n"
    )
    compact_tokens = {
        "brand": tokens["color"]["brand"],
        "viz": tokens["color"]["viz"],
        "semantic": tokens["color"]["semantic"],
    }
    body = (
        f"export const OGK_TERMS = Object.freeze({json.dumps(terminology, ensure_ascii=False, indent=2)});\n\n"
        f"export const OGK_TOKENS = Object.freeze({json.dumps(compact_tokens, ensure_ascii=False, indent=2)});\n\n"
        "export const OGK_BRAND_ASSETS = Object.freeze({\n"
        '  logoShield: "/assets/brand/logo-shield.svg",\n'
        '  iconClock: "/assets/brand/icon-clock.svg",\n'
        '  iconShieldAlert: "/assets/brand/icon-shield-alert.svg",\n'
        '  iconDevice: "/assets/brand/icon-device.svg",\n'
        "});\n"
    )
    return (header + body).encode("utf-8")


def render_extension_design_js(tokens: dict[str, Any], terminology: dict[str, Any]) -> bytes:
    header = (
        "// GENERATED FILE — DO NOT EDIT MANUALLY.\n"
        "// Source: design-system/tokens.json & design-system/terminology.json\n"
        "// Regenerate: python design-system/generate.py\n"
        "(function (root) {\n"
        "  'use strict';\n"
    )
    payload = {
        "meta": tokens["meta"],
        "colors": {
            "primary": tokens["color"]["brand"]["primary"],
            "accent": tokens["color"]["brand"]["accent"],
            "success": tokens["color"]["semantic"]["success"]["solid"],
            "warning": tokens["color"]["semantic"]["warning"]["solid"],
            "danger": tokens["color"]["semantic"]["danger"]["solid"],
        },
        "terminology": terminology,
        "extensionBadges": _resolved_extension_badges(tokens, terminology),
    }
    body = (
        f"  const OGKDesign = Object.freeze({json.dumps(payload, ensure_ascii=False, indent=2)});\n"
        "  root.OGKDesign = OGKDesign;\n"
        "  if (typeof module !== 'undefined' && module.exports) {\n"
        "    module.exports = OGKDesign;\n"
        "  }\n"
        "})(typeof globalThis !== 'undefined' ? globalThis : this);\n"
    )
    return (header + body).encode("utf-8")


def render_brand_svg(template_path: Path, tokens: dict[str, Any]) -> bytes:
    raw = template_path.read_text(encoding="utf-8")

    def _replace(match: re.Match[str]) -> str:
        val = _lookup(tokens, match.group(1))
        if not isinstance(val, str):
            raise TypeError(f"SVG token {match.group(1)!r} must resolve to a string")
        return val

    resolved = PLACEHOLDER_RE.sub(_replace, raw).strip()
    header = (
        f"<!-- GENERATED FILE — DO NOT EDIT MANUALLY. "
        f"Source: design-system/brand/{template_path.name} + design-system/tokens.json -->\n"
    )
    return (header + resolved + "\n").encode("utf-8")


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _shield_sample(nx: float, ny: float, colors: dict[str, tuple[int, int, int]]) -> tuple[int, int, int, int]:
    """Sample the canonical OpenGuard Kids shield+house icon in normalized [0, 1]^2 space.

    Matches design-system/brand/logo-shield.svg (36x36 viewBox):
      - Shield outer contour: (18,3) -> (30,8.5) -> (30,17.5) -> curve to (18,33)
      - House inner glyph: roof (18,11)->(24,16), walls x in [12,24], y in [16,23.5], door x in [16,20], y in [19,23.5]
    """
    vx = nx * 36.0
    vy = ny * 36.0
    dx = abs(vx - 18.0)

    # Outer shield boundary half-width at vy (matching SVG path M18 3 L30 8.5 V17.5 C30 25 24.8 30.8 18 33)
    if vy < 3.0 - 1.2 or vy > 33.0 + 1.2:
        return (0, 0, 0, 0)

    def half_width(y: float) -> float:
        if y < 3.0 or y > 33.0:
            return -1.0
        if y <= 8.5:
            return (y - 3.0) / 5.5 * 12.0
        if y <= 17.5:
            return 12.0
        t = (y - 17.5) / 15.5
        return 12.0 * max(0.0, 1.0 - (t ** 1.85))

    hw_outer = half_width(vy)
    # Approximate stroke width (2.4 SVG units -> 1.2 half-stroke on each side)
    if hw_outer < 0.0:
        return (0, 0, 0, 0)

    # Check outer expanded stroke boundary
    stroke = 2.4
    # Distance to top chevron edge
    top_y = 3.0 + (dx / 12.0) * 5.5
    inside_fill = (dx <= hw_outer) and (vy >= top_y) and (vy <= 33.0)

    # Border check: within stroke band of shield perimeter
    if inside_fill:
        # Distance from top slanted edge (normalized by slope factor ~1.1)
        dist_top = (vy - top_y) / 1.1
        dist_side = hw_outer - dx
        dist_bottom = (33.0 - vy) * 0.85 if vy > 27.0 else 99.0
        if min(dist_top, dist_side, dist_bottom) <= stroke * 0.92:
            r, g, b = colors["primary"]
            return (r, g, b, 255)

        # Inner warm-amber house glyph: M18 11 L24 16 V23.5 H20 V19 H16 V23.5 H12 V16 L18 11 Z
        roof_y = 11.0 + (dx / 6.0) * 5.0
        in_house = (dx <= 6.0) and (vy >= roof_y) and (vy <= 23.5)
        in_door = (dx <= 2.0) and (vy >= 19.0) and (vy <= 23.5)
        if in_house and not in_door:
            r, g, b = colors["accent"]
            return (r, g, b, 255)

        r, g, b = colors["primarySoft"]
        return (r, g, b, 255)

    return (0, 0, 0, 0)


def render_shield_png(size: int, tokens: dict[str, Any]) -> bytes:
    """Render a deterministic, 2x-supersampled RGBA PNG icon using only stdlib zlib/struct."""
    b = tokens["color"]["brand"]
    rgb_palette = {
        "primary": _hex_to_rgb(b["primary"]),
        "primarySoft": _hex_to_rgb(b["primarySoft"]),
        "accent": _hex_to_rgb(b["accent"]),
    }
    sub = 2
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG filter type 0 (None)
        for x in range(size):
            ar = ag = ab = aa = 0
            for sy in range(sub):
                ny = (y + (sy + 0.5) / sub) / size
                for sx in range(sub):
                    nx = (x + (sx + 0.5) / sub) / size
                    r, g, bl, a = _shield_sample(nx, ny, rgb_palette)
                    ar += r * a
                    ag += g * a
                    ab += bl * a
                    aa += a
            samples = sub * sub
            alpha = aa // samples
            if alpha > 0:
                red = min(255, ar // aa)
                green = min(255, ag // aa)
                blue = min(255, ab // aa)
            else:
                red = green = blue = 0
            rows.extend((red, green, blue, alpha))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def render_agent_design_tokens_py(tokens: dict[str, Any], terminology: dict[str, Any]) -> bytes:
    c = tokens["color"]
    b = c["brand"]
    s = c["surface"]
    bd = c["border"]
    t = c["text"]
    sem = c["semantic"]
    v = c["viz"]
    desk = tokens["typography"]["desktop"]

    colors = {
        "canvas": s["canvas"],
        "surface": s["card"],
        "subtle": s["subtle"],
        "border": bd["default"],
        "border_subtle": bd["subtle"],
        "border_strong": bd["strong"],
        "text_primary": t["primary"],
        "text_secondary": t["secondary"],
        "text_muted": t["muted"],
        "on_primary": t["onPrimary"],
        "primary": b["primary"],
        "primary_hover": b["primaryHover"],
        "primary_soft": b["primarySoft"],
        "primary_tint": b["primaryTint"],
        "primary_outline": b["primaryOutline"],
        "amber": b["accent"],
        "amber_soft": sem["warning"]["bg"],
        "amber_hover": b["accentHover"],
        "amber_ink": sem["warning"]["ink"],
        "amber_border": sem["warning"]["border"],
        "success": sem["success"]["base"],
        "success_soft": sem["success"]["bg"],
        "success_hover": sem["success"]["hover"],
        "success_ink": sem["success"]["ink"],
        "success_border": sem["success"]["border"],
        "danger": sem["danger"]["base"],
        "danger_solid": sem["danger"]["solid"],
        "danger_soft": sem["danger"]["bg"],
        "danger_ink": sem["danger"]["ink"],
        "danger_border": sem["danger"]["border"],
        "neutral_bg": sem["neutral"]["bg"],
        "neutral_ink": sem["neutral"]["ink"],
        "neutral_border": sem["neutral"]["border"],
        "track": v["track"],
        "disabled_bg": s["disabled"],
        "disabled_fg": t["disabled"],
    }

    content = (
        '"""GENERATED FILE — DO NOT EDIT MANUALLY.\n'
        "\n"
        "Source: design-system/tokens.json & design-system/terminology.json\n"
        "Regenerate with: python design-system/generate.py\n"
        '"""\n'
        "from __future__ import annotations\n\n"
        f"DESIGN_SYSTEM_VERSION: str = {tokens['meta']['version']!r}\n\n"
        f"COLORS: dict[str, str] = {json.dumps(colors, ensure_ascii=False, indent=4)}\n\n"
        f"SPACING: dict[str, int] = {json.dumps(tokens['spacing'], ensure_ascii=False, indent=4)}\n\n"
        f"RADII: dict[str, int] = {json.dumps(tokens['radius'], ensure_ascii=False, indent=4)}\n\n"
        f"DESKTOP_TYPOGRAPHY: dict[str, object] = {json.dumps(desk, ensure_ascii=False, indent=4)}\n\n"
        f"TERMINOLOGY: dict[str, object] = {json.dumps(terminology, ensure_ascii=False, indent=4)}\n"
    )
    return content.encode("utf-8")


def build_outputs(root: Path) -> dict[Path, bytes]:
    ds_dir = root / "design-system"
    tokens = json.loads((ds_dir / "tokens.json").read_text(encoding="utf-8"))
    terminology = json.loads((ds_dir / "terminology.json").read_text(encoding="utf-8"))

    outputs: dict[Path, bytes] = {
        root / "backend/app/assets/tokens.css": render_web_tokens_css(tokens),
        root / "backend/app/assets/ogk-terminology.js": render_web_terminology_js(tokens, terminology),
        root / "browser-extension/tokens.css": render_extension_tokens_css(tokens),
        root / "browser-extension/ogk-design.js": render_extension_design_js(tokens, terminology),
        root / "agent/design_tokens.py": render_agent_design_tokens_py(tokens, terminology),
    }

    for svg_name in BRAND_SVGS:
        src = ds_dir / "brand" / svg_name
        outputs[root / "backend/app/assets/brand" / svg_name] = render_brand_svg(src, tokens)

    for size in EXTENSION_ICON_SIZES:
        outputs[root / "browser-extension/icons" / f"icon-{size}.png"] = render_shield_png(size, tokens)

    return outputs


def sync_design_system(root: Path = REPO_ROOT, check: bool = False) -> list[Path]:
    """Write or verify all generated design-system outputs.

    Returns the list of stale/missing paths when ``check=True`` (empty when up to date),
    or the list of written paths when ``check=False``.
    """
    outputs = build_outputs(root)
    if check:
        stale: list[Path] = []
        for path, expected in sorted(outputs.items()):
            if not path.exists():
                stale.append(path)
                continue
            actual = path.read_bytes()
            if path.suffix.lower() != ".png":
                actual = actual.replace(b"\r\n", b"\n")
            if actual != expected:
                stale.append(path)
        return stale

    written: list[Path] = []
    for path, content in sorted(outputs.items()):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify OpenGuard Kids design-system assets.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root directory.")
    parser.add_argument("--check", action="store_true", help="Verify generated files match canonical sources.")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if args.check:
        stale = sync_design_system(root=root, check=True)
        if stale:
            print("Design system outputs are stale or missing:", file=sys.stderr)
            for path in stale:
                print(f"  - {path.relative_to(root).as_posix()}", file=sys.stderr)
            print("Run: python design-system/generate.py", file=sys.stderr)
            return 1
        total = len(build_outputs(root))
        print(f"Design system assets are up to date ({total} files checked).")
        return 0

    written = sync_design_system(root=root, check=False)
    print(f"Generated {len(written)} design system assets:")
    for path in written:
        print(f"  - {path.relative_to(root).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
