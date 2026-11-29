"""
Where the app window overlaps the system bars / display cutout, in pixels (Kivy side: the area to keep clear).

Android 15 draws apps edge to edge when they target API 35, and display cutouts extend the window on every API 28+ device,
so the top bar and bottom navigation can end up under the status bar, gesture bar or camera notch. A fixed "status bar
height" padding is wrong in both directions (double padding when the window is already inset). So the padding comes from the
overlap measured at runtime: the system's inset minus how far the rendering surface is already inside the window.

`overlap()` is pure and unit-tested; `read_overlap()` is the Android reader (pyjnius) with simulation for tests/desktop via
OPENSMS_FAKE_INSETS="left,top,right,bottom".
"""
import os
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class Insets:
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0


ZERO = Insets()
FAKE_ENV = "OPENSMS_FAKE_INSETS"


def overlap(system: Insets, surface: Tuple[int, int, int, int], window: Tuple[int, int]) -> Insets:
    """
    system  : insets of the system bars + cutout relative to the window edges
    surface : (left, top, right, bottom) of the rendering surface inside the window
    window  : (width, height) of the window
    -> how much of each edge of the surface is covered by a system bar
    """
    s_left, s_top, s_right, s_bottom = surface
    w, h = window
    return Insets(
        left=max(0, system.left - s_left),
        top=max(0, system.top - s_top),
        right=max(0, s_right - (w - system.right)),
        bottom=max(0, s_bottom - (h - system.bottom)),
    )


def parse_fake(value: Optional[str]) -> Optional[Insets]:
    try:
        parts = [max(0, int(float(p))) for p in str(value).split(",")]
        return Insets(*parts) if len(parts) == 4 else None
    except (TypeError, ValueError):
        return None


def read_overlap() -> Optional[Insets]:
    """Current overlap, or None when it cannot be measured (the caller then uses its fallback)."""
    fake = parse_fake(os.environ.get(FAKE_ENV))
    if fake is not None:
        return fake
    try:
        try:
            from kivy.utils import platform
        except ImportError:
            platform = "win" if os.name == "nt" else "linux"
        if platform != "android":
            return ZERO
        from jnius import autoclass
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        decor = activity.getWindow().getDecorView()
        root_insets = decor.getRootWindowInsets()
        if root_insets is None:
            return None                       # not attached yet: try again on the next refresh
        sdk = int(autoclass("android.os.Build$VERSION").SDK_INT)
        if sdk >= 30:
            Type = autoclass("android.view.WindowInsets$Type")
            ins = root_insets.getInsets(Type.systemBars() | Type.displayCutout())
            system = Insets(int(ins.left), int(ins.top), int(ins.right), int(ins.bottom))
        else:
            system = Insets(int(root_insets.getSystemWindowInsetLeft()), int(root_insets.getSystemWindowInsetTop()),
                            int(root_insets.getSystemWindowInsetRight()), int(root_insets.getSystemWindowInsetBottom()))
        surface_view = autoclass("org.libsdl.app.SDLActivity").mSurface
        Array = autoclass("java.lang.reflect.Array")
        loc = Array.newInstance(autoclass("java.lang.Integer").TYPE, 2)
        surface_view.getLocationInWindow(loc)
        left, top = int(Array.getInt(loc, 0)), int(Array.getInt(loc, 1))
        rect = (left, top, left + int(surface_view.getWidth()), top + int(surface_view.getHeight()))
        return overlap(system, rect, (int(decor.getWidth()), int(decor.getHeight())))
    except Exception as e:
        print(f"Notice: window insets unavailable: {e}")
        return None
