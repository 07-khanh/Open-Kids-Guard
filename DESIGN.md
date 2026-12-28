# OpenGuard Kids Design System

OpenGuard Kids maintains one centralized, offline-first design system shared across all four interfaces while preserving each interface's independent information architecture:

1. **Parent Web Application** (`parent-app/`, `backend/app/assets/`, `/kids/`) — two-column sidebar management workspace.
2. **Child Web Application** (`child-app/`) — calm, 4-tab age-appropriate portal (*Góc của con*).
3. **Browser Extension** (`browser-extension/`) — offline-packaged blocked page and compact 360px status popup.
4. **Windows Companion** (`agent/ui_theme.py`, `agent/child_tray.py`, `agent/notice_manager.py`, `agent/setup_wizard.py`) — lightweight pure-Tkinter/ttk native desktop companion and setup wizard.

Zero external CDNs, external font hosts, or extra UI frameworks are used; all assets operate 100% offline inside a household LAN.

---

## 1. Single Source of Truth

Only files inside [`design-system/`](./design-system/) are manually maintained:

| Source file | Responsibility |
| --- | --- |
| [`design-system/tokens.json`](./design-system/tokens.json) | Canonical platform-independent tokens: brand, surface, border, text, WCAG AA semantic colors, data-viz colors, web & desktop typography, 4px spacing scale, border radii, shadows, motion, and responsive layout widths. |
| [`design-system/terminology.json`](./design-system/terminology.json) | Canonical Vietnamese user-facing vocabulary (connectivity, policy sync, enforcement, screen time, requests, blocking reasons, enrollment, categories, app groups, commands, audit, data states, extension badges). Allows context-specific parent vs child phrasing without academic/engineering jargon. |
| [`design-system/brand/*.svg`](./design-system/brand/) | Canonical vector templates (`logo-shield.svg`, `icon-clock.svg`, `icon-shield-alert.svg`, `icon-device.svg`) using `{{color.*}}` token placeholders. |
| [`design-system/generate.py`](./design-system/generate.py) | Pure-Python stdlib deterministic generator and staleness verifier (no Pillow or Node build step required). |

---

## 2. Generated Platform Representations (Do Not Edit Manually)

Every generated file includes a `GENERATED FILE — DO NOT EDIT MANUALLY` header. Always edit the source under `design-system/` and re-run the generator:

```bash
python design-system/generate.py
```

To verify that no generated file has drifted from the canonical sources (used by automated tests and Windows packaging):

```bash
python design-system/generate.py --check
```

### Generated outputs (13 files)

| Target platform | Generated file(s) | Consumed by |
| --- | --- | --- |
| Parent & Child Web CSS | `backend/app/assets/tokens.css` | `@import url('./tokens.css')` at the top of `backend/app/assets/v1.css` (and inherited by `child-app/child.css`). |
| Parent & Child Web JS | `backend/app/assets/ogk-terminology.js` | Imported as ES module (`OGK_TERMS`, `OGK_TOKENS`, `OGK_BRAND_ASSETS`) by `v1-reports.js`, `device-status.js`, `onboarding-guide.js`, `parent-views.js`, `policy-editor.js`, `child-views.js`. |
| Shared Web Brand Assets | `backend/app/assets/brand/{logo-shield,icon-clock,icon-shield-alert,icon-device}.svg` | Referenced via `/assets/brand/*.svg` across `parent-app/index.html`, `parent-app/v1-auth.html`, `child-app/index.html`, `child-app/v1.html`, and `backend/app/kids_app.py`. |
| Browser Extension CSS | `browser-extension/tokens.css` | Self-contained offline CSS custom properties + low-level `.ogk-*` primitives (`ogk-brand`, `ogk-card`, `ogk-badge`, `ogk-btn`, `ogk-callout`, `ogk-empty`) loaded by `blocked.html` and `notices.html`. |
| Browser Extension JS | `browser-extension/ogk-design.js` | Plain-script `globalThis.OGKDesign` loaded by `worker.js` (`importScripts`), `blocked.html`, and `notices.html` for badge colors, titles, and Vietnamese labels. |
| Browser Extension Icons | `browser-extension/icons/icon-{16,32,48,128}.png` | Deterministic 2×-supersampled RGBA PNGs rendered from the canonical shield+house geometry and `color.brand.*` tokens, referenced in `browser-extension/manifest.json`, `blocked.html`, and `notices.html`. |
| Windows Tkinter Companion | `agent/design_tokens.py` | Imported by `agent/ui_theme.py`, `agent/child_tray.py`, and `agent/notice_manager.py`. Registered in `agent/bundle_check.py` (`CORE_MODULES`) and `packaging/windows-agent.spec` (`hiddenimports`). |

---

## 3. Core Visual Identity

Preserve the established OpenGuard Kids visual language across all updates:

- **Brand Primary:** Royal Blue `#2E54DB` (hover `#2344BC`, soft `#EEF2FF`, tint `#F0F4FF`, outline `#C7D2FE` — WCAG AA compliant).
- **Brand Accent:** Warm Amber `#F6B91E` (soft `#FEF7E0`, hover `#B45309`) — used for the house emblem inside the shield and warning/highlight accents.
- **Surfaces:** Soft neutral canvas `#F5F7FA`, crisp white cards `#FFFFFF`, subtle surface `#F8F9FC`, default border `#E5E8EF`.
- **Text:** Deep slate primary `#1E2433`, secondary `#475569`, muted `#5A6577`, disabled `#64748B`.
- **Semantic Status (WCAG AA foreground contrast):**
  - Success: base `#2EC46C`, hover/solid `#15803D`, bg `#E9F9F0`, ink `#166534`, border `#A7F3D0`.
  - Warning: base `#F6B91E`, hover/solid `#B45309`, bg `#FEF6E0`, ink `#92400E`, border `#FDE68A`.
  - Danger: base `#EF4444`, solid `#DC2626`, hover `#B91C1C`, bg `#FEECEC`, ink `#B91C1C`, border `#FECACA`.
  - Neutral: bg `#F1F5F9`, ink `#475569`, border `#CBD5E1`.
- **Typography:**
  - Web: Locally bundled `'Plus Jakarta Sans'` (via `backend/app/assets/fonts.css`) with `'Inter'` / system sans fallback (`--font-sans`), locally bundled `'JetBrains Mono'` / system monospace (`--font-mono`), 14px parent / 14.5px child base size.
  - Desktop Companion: `Segoe UI` (Windows) / `SF Pro Text` (macOS) / `DejaVu Sans` (Linux) with tabular-friendly sizes defined in `typography.desktop.scale`.

---

## 4. Shared Components vs Independent Information Architectures

### Share low-level foundations
- **Web (`v1.css` + `tokens.css`):** buttons, inputs, status badges, bordered cards, progress bars, SVG analytical bar charts (`v1-reports.js`), empty states, callouts, modals, and brand assets (`/assets/brand/*.svg`).
- **Extension (`tokens.css`):** `.ogk-brand`, `.ogk-card`, `.ogk-badge-*`, `.ogk-btn-*`, `.ogk-callout`, `.ogk-empty`.
- **Windows Companion (`agent/ui_theme.py`):** `make_card`, `make_button`, `set_button_enabled`, `StatusPill`, `QuotaProgressBar`, `draw_brand_shield`, `apply_brand_icon`, `configure_ttk_styles`.

### Keep layouts role-specific
- Do **not** embed the parent sidebar or policy administration forms inside the child portal (`child-app/`), extension popup (`notices.html`), or Windows tray companion (`child_tray.py`).
- Keep security-critical copy accurate across surfaces (for example, certificate SHA-256 verification during enrollment, honest offline/expired enforcement status, and never rendering missing telemetry as confirmed `0 phút`).

---

## 5. Updating Tokens, Terminology, or Brand Assets

1. Edit `design-system/tokens.json`, `design-system/terminology.json`, or `design-system/brand/*.svg`.
2. Run `python design-system/generate.py`.
3. Verify staleness check passes: `python design-system/generate.py --check`.
4. Run regression suites:
   - `pytest backend/tests/test_design_system.py backend/tests/test_v1_dashboards.py backend/tests/test_companion_ui.py`
   - `node --test frontend-tests/*.test.cjs browser-extension/tests/*.test.cjs`
5. Visually inspect the rendered Parent Web, Child Web, Browser Extension (`blocked.html`, `notices.html`), and Tkinter Companion at 100% zoom.
6. Packaging gate: `packaging/build-windows.ps1` automatically executes `python design-system/generate.py --check` before invoking PyInstaller so `OGK-Agent.exe` cannot be built with stale tokens.

---

## 6. Long-Term UI/UX & Copy Principles

- **Self-descriptive interfaces:** Prefer clear headings, intuitive layouts, and exact action labels over explanatory paragraphs that merely restate titles, controls, or displayed counts.
- **Minimal, useful UI copy:** Write concise, natural Vietnamese with standardized terms (`Yêu cầu của con`, `Hồ sơ của con`, `Trang web`, `Trực tuyến` / `Ngoại tuyến`, `Cho phép` / `Chặn` / `Cần xin phép`, `Đã áp dụng` / `Chờ đồng bộ`).
- **Progressive disclosure:** Keep normal workflows focused on everyday parental decisions; tuck secondary technical details (executable filenames, SHA-256 hashes, device IDs, internal policy versions, IPs, raw DNS counts, and deduplication notes) into expandable detail views or secondary dialogs while keeping them accessible for troubleshooting and transparency.
- **Consistent information hierarchy:** Reserve cards for meaningful groups, avoid nested bordered boxes, prefer compact tables/lists for repeated rules and records, and use consistent toolbars and primary/secondary/tertiary/destructive action styles.
- **Shared design tokens:** Reuse tokens from `design-system/tokens.json` and `design-system/terminology.json` rather than scattering one-off overrides.
- **Meaningful status indicators:** Use badges and semantic warning colors sparingly to convey actionable state (never repeating the same state across adjacent controls, and never relying on color alone).
- **Preserve essential safety, privacy, and accessibility:** Never trim validation rules, privacy disclosures, destructive-action warnings, offline deletion-pending guarantees, security verification steps, or ARIA labels in the name of minimalism.
