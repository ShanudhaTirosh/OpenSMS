"""System-bar icon contrast for edge-to-edge (pure policy + a guarded Android applier)."""
from typing import Tuple


def icon_appearance(theme_style: str) -> Tuple[bool, bool]:
    """(light_status_bar, light_navigation_bar): True means DARK icons on a light bar.
    The status bar always sits over the dark navy top bar -> light icons. The bottom strip follows the theme."""
    return False, str(theme_style).lower() != "dark"


def apply_icon_appearance(theme_style: str) -> bool:
    """Android 11+ only; returns False when not applicable. Cosmetic: any failure is ignored."""
    try:
        from kivy.utils import platform
        if platform != "android":
            return False
        from jnius import autoclass
        from android.runnable import run_on_ui_thread
        sdk = int(autoclass("android.os.Build$VERSION").SDK_INT)
        if sdk < 30:
            return False
        light_status, light_nav = icon_appearance(theme_style)

        @run_on_ui_thread
        def _apply():
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            controller = activity.getWindow().getInsetsController()
            if controller is None:
                return
            Appearance = autoclass("android.view.WindowInsetsController")
            mask = Appearance.APPEARANCE_LIGHT_STATUS_BARS | Appearance.APPEARANCE_LIGHT_NAVIGATION_BARS
            value = (Appearance.APPEARANCE_LIGHT_STATUS_BARS if light_status else 0) | \
                    (Appearance.APPEARANCE_LIGHT_NAVIGATION_BARS if light_nav else 0)
            controller.setSystemBarsAppearance(value, mask)
        _apply()
        return True
    except Exception as e:
        print(f"Notice: system bar icon colours unchanged: {e}")
        return False
