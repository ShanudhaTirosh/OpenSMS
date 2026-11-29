"""
Design tokens: the one place where spacing, shape, motion and the semantic colours are defined.

No Kivy import here on purpose: the contrast / grid rules are unit-tested on any machine (tests/test_stage3_design.py).

Layout
  * spacing is a 4 dp grid; radii and motion durations are named, not typed inline
  * type uses KivyMD's Material 3 roles (font_style + role); `TYPE` documents which role each purpose uses
  * colours: neutral surfaces come from KivyMD's own M3 scheme (theme_cls.*Color, so dynamic colour works); only the
    SEMANTIC colours that M3 has no role for (success / warning / info / neutral status) live here, each with a light and
    a dark value that meets WCAG AA (4.5:1 for text) on the real KivyMD surfaces.
"""
from dataclasses import dataclass, fields
from typing import Tuple

RGBA = Tuple[float, float, float, float]

# ---------------------------------------------------------------- spacing (dp) - 4 dp grid
SP_XS, SP_SM, SP_MD, SP_LG, SP_XL, SP_XXL = 4, 8, 12, 16, 24, 32
SPACING = {"xs": SP_XS, "sm": SP_SM, "md": SP_MD, "lg": SP_LG, "xl": SP_XL, "xxl": SP_XXL}

# ---------------------------------------------------------------- shape (dp corner radius)
RADIUS = {"sm": 8, "md": 12, "lg": 16, "xl": 28}

# ---------------------------------------------------------------- large system fonts
# Control labels (buttons, fields, bottom bar) cannot wrap in KivyMD, so they stop growing here; text and list rows scale fully.
MAX_CONTROL_FONT_SCALE = 1.3


def control_font_factor(system_scale=None) -> float:
    """How much control labels are enlarged: the system font scale, capped. Width thresholds are multiplied by this."""
    if system_scale is None:
        try:
            from kivy.metrics import Metrics
            system_scale = float(Metrics.fontscale)
        except Exception:
            system_scale = 1.0
    return max(1.0, min(float(system_scale), MAX_CONTROL_FONT_SCALE))


# ---------------------------------------------------------------- touch targets (dp)
MIN_TOUCH_TARGET = 48

# ---------------------------------------------------------------- motion (seconds)
DURATION = {"short": 0.15, "medium": 0.25, "long": 0.40}
EASING = {"standard": "out_cubic", "enter": "out_quad", "exit": "in_quad"}

# ---------------------------------------------------------------- type: purpose -> (KivyMD font_style, role)
TYPE = {
    "screen_title": ("Headline", "small"),
    "section_title": ("Title", "medium"),
    "body": ("Body", "medium"),
    "body_small": ("Body", "small"),
    "label": ("Label", "medium"),
    "metric": ("Display", "small"),
}

# ---------------------------------------------------------------- surfaces assumed by the contrast tests
# (KivyMD "Blue" scheme, read from theme_cls.surfaceColor)
SURFACE = {"Light": (0.984, 0.973, 0.996), "Dark": (0.055, 0.055, 0.071)}


@dataclass(frozen=True)
class Palette:
    # semantic foregrounds (text and icons)
    success: RGBA
    warning: RGBA
    error: RGBA
    info: RGBA
    neutral: RGBA
    # translucent containers behind them
    success_bg: RGBA
    warning_bg: RGBA
    error_bg: RGBA
    info_bg: RGBA
    # card tints drawn over the page surface (three elevations)
    card: RGBA
    card_raised: RGBA
    header: RGBA
    # chrome
    app_bar: RGBA
    skeleton: RGBA
    # solid action colours: always used with WHITE text, same in both themes
    go: RGBA
    stop: RGBA
    danger: RGBA
    neutral_solid: RGBA


LIGHT = Palette(
    success=(0.07, 0.43, 0.19, 1), warning=(0.54, 0.31, 0.02, 1), error=(0.68, 0.15, 0.15, 1),
    info=(0.10, 0.34, 0.78, 1), neutral=(0.32, 0.35, 0.40, 1),
    success_bg=(0.10, 0.65, 0.35, 0.12), warning_bg=(0.85, 0.55, 0.10, 0.14),
    error_bg=(0.72, 0.18, 0.18, 0.10), info_bg=(0.15, 0.45, 0.85, 0.12),
    card=(0.08, 0.16, 0.32, 0.08), card_raised=(0.08, 0.28, 0.52, 0.12), header=(0.08, 0.28, 0.52, 0.16),
    app_bar=(0.06, 0.16, 0.32, 1), skeleton=(0.5, 0.5, 0.55, 0.14),
    go=(0.10, 0.50, 0.26, 1), stop=(0.72, 0.33, 0.06, 1), danger=(0.72, 0.18, 0.18, 1), neutral_solid=(0.35, 0.35, 0.35, 1),
)

DARK = Palette(
    success=(0.40, 0.85, 0.55, 1), warning=(1.00, 0.75, 0.30, 1), error=(0.98, 0.55, 0.55, 1),
    info=(0.55, 0.78, 1.00, 1), neutral=(0.70, 0.73, 0.78, 1),
    success_bg=(0.10, 0.55, 0.30, 0.35), warning_bg=(0.75, 0.45, 0.10, 0.35),
    error_bg=(0.98, 0.45, 0.45, 0.18), info_bg=(0.15, 0.35, 0.70, 0.35),
    card=(0.12, 0.18, 0.28, 0.5), card_raised=(0.09, 0.20, 0.35, 0.6), header=(0.09, 0.22, 0.38, 0.8),
    app_bar=(0.08, 0.12, 0.20, 1), skeleton=(0.5, 0.5, 0.55, 0.14),
    go=(0.10, 0.50, 0.26, 1), stop=(0.72, 0.33, 0.06, 1), danger=(0.72, 0.18, 0.18, 1), neutral_solid=(0.35, 0.35, 0.35, 1),
)

FIELDS = tuple(f.name for f in fields(Palette))


def palette(style: str) -> Palette:
    return DARK if str(style).lower() == "dark" else LIGHT


# ---------------------------------------------------------------- status colours (message lifecycle)
# key -> palette field that colours it, so status chips follow the theme and share one set of colours
STATUS_TONE = {"queued": "neutral", "submitted": "info", "sent": "success", "delivered": "success",
               "failed": "error", "unknown": "warning"}


def status_color(key: str, style: str = "Light") -> RGBA:
    tone = STATUS_TONE.get(str(key).lower())
    return getattr(palette(style), tone) if tone else palette(style).neutral


# ---------------------------------------------------------------- WCAG helpers (also used by the tests)
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb) -> float:
    r, g, b = rgb[:3]
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def composite(fg: RGBA, bg_rgb) -> Tuple[float, float, float]:
    a = fg[3]
    return tuple(fg[i] * a + bg_rgb[i] * (1 - a) for i in range(3))


def contrast(a_rgb, b_rgb) -> float:
    la, lb = luminance(a_rgb), luminance(b_rgb)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)
