"""Dynamic colour (Material You): availability rules, kept free of Kivy so they can be unit-tested anywhere."""
from typing import Optional

MIN_SDK = 31   # Android 12: the first release where the system itself derives colours from the wallpaper


def supported(sdk_int: Optional[int]) -> bool:
    return sdk_int is not None and sdk_int >= MIN_SDK


def android_sdk_int() -> Optional[int]:
    """The device's Android SDK level, or None off-Android / when it cannot be read."""
    try:
        from kivy.utils import platform
        if platform != "android":
            return None
        from jnius import autoclass
        return int(autoclass("android.os.Build$VERSION").SDK_INT)
    except Exception:
        return None


def is_supported() -> bool:
    return supported(android_sdk_int())
