"""What the system Back gesture / button should do right now (pure, shared by the key handler and predictive back)."""
from typing import Optional

SCREENS_WITH_BACK = ("Settings", "Logs", "Mesh", "System", "API", "Messages")   # everything except the SMS home screen


def back_action(dialog_open: bool, drawer_open: bool, screen: str) -> Optional[str]:
    """'dialog' | 'drawer' | 'screen' when the app itself handles Back; None at the home screen (let the system leave the app)."""
    if dialog_open:
        return "dialog"
    if drawer_open:
        return "drawer"
    if screen in SCREENS_WITH_BACK:
        return "screen"
    return None
