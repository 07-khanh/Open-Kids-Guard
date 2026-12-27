"""Shared OpenGuard Kids desktop UI theme for Tkinter/ttk companions.

Consumes generated design tokens from ``agent.design_tokens`` (canonical source:
``design-system/tokens.json`` & ``design-system/terminology.json``) and maps
them onto lightweight, zero-dependency pure Tkinter/ttk widgets.
"""
from __future__ import annotations

import os
import sys

from agent.design_tokens import COLORS, DESKTOP_TYPOGRAPHY, RADII, SPACING, TERMINOLOGY

_desk = DESKTOP_TYPOGRAPHY
FONT_FAMILY = (
    str(_desk['windowsFamily'])
    if os.name == 'nt'
    else (str(_desk['macFamily']) if sys.platform == 'darwin' else str(_desk['linuxFamily']))
)
MONO_FAMILY = (
    str(_desk['windowsMono'])
    if os.name == 'nt'
    else (str(_desk['macMono']) if sys.platform == 'darwin' else str(_desk['linuxMono']))
)

_scale = _desk['scale']
assert isinstance(_scale, dict)


def _font_tuple(family: str, key: str) -> tuple:
    entry = _scale[key]
    size = int(entry['size'])
    weight = str(entry['weight'])
    return (family, size, weight) if weight != 'normal' else (family, size)


FONTS = {
    'brand': _font_tuple(FONT_FAMILY, 'brand'),
    'title': _font_tuple(FONT_FAMILY, 'title'),
    'section': _font_tuple(FONT_FAMILY, 'section'),
    'card_label': _font_tuple(FONT_FAMILY, 'cardLabel'),
    'hero': _font_tuple(FONT_FAMILY, 'hero'),
    'body': _font_tuple(FONT_FAMILY, 'body'),
    'body_bold': _font_tuple(FONT_FAMILY, 'bodyBold'),
    'caption': _font_tuple(FONT_FAMILY, 'caption'),
    'pill': _font_tuple(FONT_FAMILY, 'pill'),
    'button': _font_tuple(FONT_FAMILY, 'button'),
    'mono': _font_tuple(MONO_FAMILY, 'mono'),
}

_DPI_ENABLED = False


def enable_windows_dpi_awareness() -> bool:
    """Enable Windows DPI awareness before creating Tk windows so text stays crisp."""
    global _DPI_ENABLED
    if _DPI_ENABLED or os.name != 'nt':
        return _DPI_ENABLED
    try:
        import ctypes
        shcore = getattr(ctypes.windll, 'shcore', None)
        if shcore is not None:
            # 2 = PROCESS_PER_MONITOR_DPI_AWARE, 1 = PROCESS_SYSTEM_DPI_AWARE
            for level in (2, 1):
                res = shcore.SetProcessDpiAwareness(level)
                if res in (0, -2147024891):  # S_OK or E_ACCESSDENIED (already set)
                    _DPI_ENABLED = True
                    return True
        user32 = getattr(ctypes.windll, 'user32', None)
        if user32 is not None and user32.SetProcessDPIAware():
            _DPI_ENABLED = True
            return True
    except Exception:
        return False
    return False


def configure_ttk_styles(root) -> None:
    """Apply flat clam-based ttk styles matching the web design system."""
    try:
        from tkinter import ttk
        style = ttk.Style(root)
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure(
            'OGK.Treeview',
            background=COLORS['surface'],
            fieldbackground=COLORS['surface'],
            foreground=COLORS['text_primary'],
            rowheight=32,
            borderwidth=0,
            font=FONTS['body'],
        )
        style.map(
            'OGK.Treeview',
            background=[('selected', COLORS['primary_soft'])],
            foreground=[('selected', COLORS['primary'])],
        )
        style.configure(
            'OGK.Treeview.Heading',
            background=COLORS['subtle'],
            foreground=COLORS['text_secondary'],
            relief='flat',
            borderwidth=0,
            padding=(10, 8),
            font=FONTS['card_label'],
        )
        style.map('OGK.Treeview.Heading', background=[('active', COLORS['border_subtle'])])
        style.configure(
            'OGK.Vertical.TScrollbar',
            troughcolor=COLORS['canvas'],
            background=COLORS['border_strong'],
            borderwidth=0,
            arrowsize=12,
        )
        style.map('OGK.Vertical.TScrollbar', background=[('active', COLORS['text_secondary'])])
    except Exception:
        pass


def create_brand_icon_photo(tk_module, size: int = 32):
    """Build a crisp OpenGuard Kids blue-shield + amber-house PhotoImage without Pillow."""
    img = tk_module.PhotoImage(width=size, height=size)
    cx = (size - 1) / 2.0
    for y in range(size):
        ny = y / max(1, size - 1)
        # Shield half-width tapers smoothly below ny=0.55 down to a rounded point.
        if ny < 0.10 or ny > 0.94:
            continue
        if ny < 0.22:
            # Top chevron peak
            half_w = (ny - 0.08) / 0.14 * 0.42
        elif ny <= 0.54:
            half_w = 0.42
        else:
            t = (ny - 0.54) / 0.40
            half_w = 0.42 * max(0.0, 1.0 - t * t)
        if half_w <= 0:
            continue
        row_pixels = []
        x_start = max(0, int(round(cx - half_w * size)))
        x_end = min(size - 1, int(round(cx + half_w * size)))
        for x in range(x_start, x_end + 1):
            nx = abs(x - cx) / max(1, size)
            on_border = (
                nx >= half_w - 0.095
                or ny <= 0.16 + abs(x - cx) / max(1, size) * 0.28
                or (ny > 0.54 and nx >= max(0.0, half_w - 0.11))
            )
            # Golden amber house emblem in center
            in_roof = 0.30 <= ny <= 0.48 and nx <= (ny - 0.28) * 1.15 and nx <= 0.21
            in_body = 0.48 < ny <= 0.72 and nx <= 0.16
            in_door = 0.58 <= ny <= 0.72 and nx <= 0.055
            if on_border:
                color = COLORS['primary']
            elif (in_roof or in_body) and not in_door:
                color = COLORS['amber']
            else:
                color = COLORS['primary_soft']
            row_pixels.append(color)
        if row_pixels:
            img.put('{' + ' '.join(row_pixels) + '}', to=(x_start, y))
    return img


def apply_brand_icon(tk_module, window) -> None:
    """Replace the default Tk feather icon with the OpenGuard Kids shield."""
    if not hasattr(tk_module, 'PhotoImage') or not hasattr(window, 'iconphoto'):
        return
    try:
        icon = create_brand_icon_photo(tk_module, 32)
        window.iconphoto(True, icon)
        # Keep a reference on the window so Tk does not garbage-collect the PhotoImage.
        window._ogk_brand_icon = icon
    except Exception:
        pass


def draw_brand_shield(tk_module, parent, *, size: int = 32, bg: str = COLORS['surface']):
    """Render the crisp OpenGuard Kids shield emblem on a small Canvas."""
    canvas = tk_module.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
    s = size / 36.0
    shield_pts = [
        18 * s, 3 * s,
        30 * s, 8.5 * s,
        30 * s, 18 * s,
        26 * s, 26.5 * s,
        18 * s, 33 * s,
        10 * s, 26.5 * s,
        6 * s, 18 * s,
        6 * s, 8.5 * s,
    ]
    canvas.create_polygon(
        shield_pts,
        fill=COLORS['primary_soft'],
        outline=COLORS['primary'],
        width=max(2, int(round(2.4 * s))),
        smooth=False,
    )
    house_pts = [
        18 * s, 11 * s,
        24 * s, 16 * s,
        24 * s, 23.5 * s,
        20 * s, 23.5 * s,
        20 * s, 19 * s,
        16 * s, 19 * s,
        16 * s, 23.5 * s,
        12 * s, 23.5 * s,
        12 * s, 16 * s,
    ]
    canvas.create_polygon(house_pts, fill=COLORS['amber'], outline='')
    return canvas


def make_card(tk_module, parent, *, padx: int = 18, pady: int = 16, border: str = COLORS['border']):
    """Create a crisp flat white card with a 1px border."""
    return tk_module.Frame(
        parent,
        bg=COLORS['surface'],
        highlightbackground=border,
        highlightcolor=border,
        highlightthickness=1,
        padx=padx,
        pady=pady,
    )


_BUTTON_VARIANTS = {
    'primary': {
        'bg': COLORS['primary'],
        'fg': COLORS['on_primary'],
        'hover_bg': COLORS['primary_hover'],
        'hover_fg': COLORS['on_primary'],
        'border': COLORS['primary'],
    },
    'soft': {
        'bg': COLORS['primary_tint'],
        'fg': COLORS['primary'],
        'hover_bg': COLORS['primary'],
        'hover_fg': COLORS['on_primary'],
        'border': COLORS['primary_soft'],
    },
    'soft_success': {
        'bg': COLORS['success_soft'],
        'fg': COLORS['success_ink'],
        'hover_bg': COLORS['success_hover'],
        'hover_fg': COLORS['on_primary'],
        'border': COLORS['success_border'],
    },
    'soft_amber': {
        'bg': COLORS['amber_soft'],
        'fg': COLORS['amber_ink'],
        'hover_bg': COLORS['amber_hover'],
        'hover_fg': COLORS['on_primary'],
        'border': COLORS['amber_border'],
    },
    'outline': {
        'bg': COLORS['surface'],
        'fg': COLORS['text_primary'],
        'hover_bg': COLORS['primary_soft'],
        'hover_fg': COLORS['primary'],
        'border': COLORS['border'],
    },
    'danger': {
        'bg': COLORS['danger_solid'],
        'fg': COLORS['on_primary'],
        'hover_bg': COLORS['danger_ink'],
        'hover_fg': COLORS['on_primary'],
        'border': COLORS['danger_solid'],
    },
    'row': {
        'bg': COLORS['surface'],
        'fg': COLORS['text_primary'],
        'hover_bg': COLORS['subtle'],
        'hover_fg': COLORS['primary'],
        'border': COLORS['surface'],
    },
}


def make_button(
    tk_module,
    parent,
    text: str,
    command,
    *,
    variant: str = 'primary',
    padx: int = 14,
    pady: int = 9,
    anchor: str = 'center',
    font=None,
):
    """Create a flat modern Tk button with hover, focus, and disabled visual states."""
    spec = _BUTTON_VARIANTS.get(variant, _BUTTON_VARIANTS['primary'])
    btn = tk_module.Button(
        parent,
        text=text,
        command=command,
        font=font or FONTS['button'],
        bg=spec['bg'],
        fg=spec['fg'],
        activebackground=spec['hover_bg'],
        activeforeground=spec['hover_fg'],
        disabledforeground=COLORS['disabled_fg'],
        relief='flat',
        bd=0,
        highlightthickness=1,
        highlightbackground=spec['border'],
        highlightcolor=COLORS['primary'],
        padx=padx,
        pady=pady,
        anchor=anchor,
        cursor='hand2',
        takefocus=True,
    )

    def _is_enabled() -> bool:
        try:
            return str(btn.cget('state')) != 'disabled'
        except Exception:
            return True

    def _on_enter(_event=None):
        if _is_enabled():
            btn.configure(bg=spec['hover_bg'], fg=spec['hover_fg'])

    def _on_leave(_event=None):
        if _is_enabled():
            btn.configure(bg=spec['bg'], fg=spec['fg'])

    def _on_focus_in(_event=None):
        if _is_enabled():
            btn.configure(highlightthickness=2, highlightbackground=COLORS['primary'])

    def _on_focus_out(_event=None):
        btn.configure(highlightthickness=1, highlightbackground=spec['border'])

    btn.bind('<Enter>', _on_enter)
    btn.bind('<Leave>', _on_leave)
    btn.bind('<FocusIn>', _on_focus_in)
    btn.bind('<FocusOut>', _on_focus_out)
    btn._ogk_variant = spec
    return btn


def set_button_enabled(btn, enabled: bool) -> None:
    """Toggle button enabled/disabled state with clear visual styling."""
    spec = getattr(btn, '_ogk_variant', _BUTTON_VARIANTS['outline'])
    if enabled:
        btn.configure(
            state='normal',
            bg=spec['bg'],
            fg=spec['fg'],
            cursor='hand2',
            highlightbackground=spec['border'],
        )
    else:
        btn.configure(
            state='disabled',
            bg=COLORS['disabled_bg'],
            fg=COLORS['disabled_fg'],
            cursor='arrow',
            highlightbackground=COLORS['border_subtle'],
        )


class StatusPill:
    """Accessible semantic status badge (dot + text on soft tinted pill)."""

    TONES = {
        'online': (COLORS['success_soft'], COLORS['success_ink'], COLORS['success_border']),
        'success': (COLORS['success_soft'], COLORS['success_ink'], COLORS['success_border']),
        'offline': (COLORS['amber_soft'], COLORS['amber_ink'], COLORS['amber_border']),
        'warning': (COLORS['amber_soft'], COLORS['amber_ink'], COLORS['amber_border']),
        'danger': (COLORS['danger_soft'], COLORS['danger_ink'], COLORS['danger_border']),
        'neutral': (COLORS['neutral_bg'], COLORS['neutral_ink'], COLORS['border']),
        'info': (COLORS['primary_soft'], COLORS['primary'], COLORS['primary_outline']),
    }

    def __init__(self, tk_module, parent, text: str = 'Đang kết nối…', tone: str = 'neutral'):
        self.label = tk_module.Label(
            parent,
            text=f'● {text}',
            font=FONTS['pill'],
            padx=10,
            pady=4,
            highlightthickness=1,
        )
        self.set(text, tone)

    def pack(self, *args, **kwargs):
        return self.label.pack(*args, **kwargs)

    def grid(self, *args, **kwargs):
        return self.label.grid(*args, **kwargs)

    def set(self, text: str, tone: str = 'neutral') -> None:
        bg, fg, border = self.TONES.get(tone, self.TONES['neutral'])
        self.label.configure(
            text=f'● {text}',
            bg=bg,
            fg=fg,
            highlightbackground=border,
            highlightcolor=border,
        )


class QuotaProgressBar:
    """Lightweight 6px horizontal progress bar on Canvas (no complex geometry hacks)."""

    def __init__(self, tk_module, parent, *, height: int = 8, bg: str = COLORS['surface']):
        self.height = height
        self.fraction = 0.0
        self.fill_color = COLORS['primary']
        self.canvas = tk_module.Canvas(
            parent,
            height=height,
            bg=bg,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.bind('<Configure>', lambda _e: self._redraw())

    def set(self, fraction: float, level: str = 'ok') -> None:
        self.fraction = max(0.0, min(1.0, float(fraction)))
        self.fill_color = (
            COLORS['danger'] if level == 'high'
            else COLORS['amber'] if level == 'warn'
            else COLORS['primary']
        )
        self._redraw()

    def _redraw(self) -> None:
        w = max(1, self.canvas.winfo_width())
        h = self.height
        self.canvas.delete('all')
        self.canvas.create_rectangle(0, 0, w, h, fill=COLORS['track'], outline='')
        fill_w = int(round(w * self.fraction))
        if fill_w > 0:
            self.canvas.create_rectangle(0, 0, fill_w, h, fill=self.fill_color, outline='')
