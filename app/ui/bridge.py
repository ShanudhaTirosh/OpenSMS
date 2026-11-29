"""Kivy side of the design system: `app.ui` exposes every palette token as an observable colour for KV rules."""
from kivy.event import EventDispatcher

from ui.tokens import FIELDS, palette

# A wallpaper-derived container is lighter than the fixed navy tint, so in the dark scheme the tint is applied more gently:
# 0.65 keeps every semantic colour at AA (4.5:1) on all nine test wallpapers (see tests/test_stage3_design.py).
DYNAMIC_DARK_ALPHA_SCALE = 0.65


class UiTokens(EventDispatcher):
    """KV: `md_bg_color: app.ui.card`, `text_color: app.ui.success`. Call `apply(style)` when the theme changes."""

    def __init__(self, style: str = "Light", **kw):
        super().__init__(**kw)
        pal = palette(style)
        for name in FIELDS:                       # one observable list property per token, on this instance
            self.create_property(name, list(getattr(pal, name)))

    def apply(self, style: str, theme_cls=None) -> None:
        pal = palette(style)
        for name in FIELDS:
            setattr(self, name, list(getattr(pal, name)))
        if theme_cls is not None and getattr(theme_cls, "dynamic_color", False):
            self._follow_dynamic_scheme(style, pal, theme_cls)

    def _follow_dynamic_scheme(self, style: str, pal, theme_cls) -> None:
        """
        With wallpaper colours on, the card tints take their hue from the scheme (same alphas as the fixed tints, so
        the semantic text colours keep their contrast). The app bar and the semantic / action colours stay fixed on
        purpose: white text on the bar and the status colours are verified for AA and must not depend on a wallpaper.
        """
        dark = str(style).lower() == "dark"
        base = theme_cls.primaryContainerColor if dark else theme_cls.primaryColor
        rgb = [float(c) for c in base[:3]]
        scale = DYNAMIC_DARK_ALPHA_SCALE if dark else 1.0
        for name in ("card", "card_raised", "header"):
            setattr(self, name, rgb + [getattr(pal, name)[3] * scale])
