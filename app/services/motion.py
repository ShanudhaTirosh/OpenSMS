"""Reduced-effects policy (pure Python, no Kivy): when animations should be skipped, and how to read the Android signals."""
from typing import Optional, Tuple

PREF_AUTO = "auto"   # follow the device: low-RAM devices and "animations off" in system settings reduce effects
PREF_ON = "on"       # the user asked for reduced effects
PREF_OFF = "off"     # never reduce (kept for completeness; the Settings switch only toggles auto <-> on)
PREFS = (PREF_AUTO, PREF_ON, PREF_OFF)


def normalize_pref(value) -> str:
    return value if value in PREFS else PREF_AUTO


def should_reduce(pref: str, low_ram: bool, animator_scale: Optional[float], transition_scale: Optional[float] = None) -> bool:
    pref = normalize_pref(pref)
    if pref == PREF_ON:
        return True
    if pref == PREF_OFF:
        return False
    if low_ram:
        return True
    return any(scale is not None and scale == 0 for scale in (animator_scale, transition_scale))


def read_system() -> Tuple[bool, Optional[float], Optional[float]]:
    """(is_low_ram_device, animator_duration_scale, transition_animation_scale); (False, None, None) off-Android."""
    try:
        from kivy.utils import platform
        if platform != "android":
            return False, None, None
        from jnius import autoclass
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        Context = autoclass("android.content.Context")
        low_ram = bool(activity.getSystemService(Context.ACTIVITY_SERVICE).isLowRamDevice())
        resolver = activity.getContentResolver()
        Global = autoclass("android.provider.Settings$Global")

        def scale(name):
            try:
                return float(Global.getFloat(resolver, name, 1.0))
            except Exception:
                return None
        return low_ram, scale("animator_duration_scale"), scale("transition_animation_scale")
    except Exception:
        return False, None, None
