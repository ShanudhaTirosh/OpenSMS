"""Small fixes and helpers for KivyMD widgets used across the screens."""
from kivy.metrics import Metrics

from ui.tokens import control_font_factor


def set_button_style(button, style: str) -> None:
    """
    Change an MDButton's style at runtime AND refresh its label colour.

    KivyMD computes MDButtonText's colour from the button style only when the label is created. Changing `button.style`
    later (filter chips, scope toggles) recolours the background but leaves the old label colour: a freshly selected
    "filled" chip then has a label the same colour as its fill (invisible), and a deselected one loses its label.
    Toggling theme_text_color re-evaluates KivyMD's own colour rule, so the label keeps following the theme as well.
    """
    from kivymd.uix.button import MDButtonText

    button.style = style
    for child in button.walk(restrict=True):
        if isinstance(child, MDButtonText):
            child.theme_text_color = "Custom"
            child.theme_text_color = "Primary"


def cap_font_on_change(widget, value) -> None:
    """
    KivyMD's text field sets its hint label's size from the theme (sp, so it grows with the system font) every time the
    field is focused or cleared, which a KV rule cannot cap. Called from the label's on_font_size: whenever the system font
    scale is above the control cap, scale the value back down to the cap (guarded against re-entry).
    """
    if getattr(widget, "_font_cap_guard", False):
        return
    scale = float(Metrics.fontscale)
    cap = control_font_factor(scale)
    if scale <= cap:
        return
    widget._font_cap_guard = True
    try:
        widget.font_size = value * cap / scale
    finally:
        widget._font_cap_guard = False


def cap_font_soon(widget) -> None:
    """The text field assigns the hint size during its own setup, after this widget's KV rules ran: cap it one frame later."""
    from kivy.clock import Clock
    Clock.schedule_once(lambda dt: cap_font_on_change(widget, widget.font_size), 0)
