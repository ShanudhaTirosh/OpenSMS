"""Kivy side of the window insets: `app.insets.<left|top|right|bottom>` (pixels) for KV padding."""
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.event import EventDispatcher
from kivy.properties import NumericProperty

from services import insets as svc


class WindowInsets(EventDispatcher):
    left = NumericProperty(0)
    top = NumericProperty(0)
    right = NumericProperty(0)
    bottom = NumericProperty(0)

    def __init__(self, fallback=None, **kw):
        super().__init__(**kw)
        self._fallback = fallback                     # callable -> svc.Insets, used when the overlap cannot be measured
        self._pending = None
        Window.bind(size=lambda *_: self.refresh_soon())

    def refresh_soon(self, delay: float = 0.3) -> None:
        """Rotation / split-screen / bar changes settle a moment after the size event."""
        if self._pending is not None:
            self._pending.cancel()
        self._pending = Clock.schedule_once(lambda dt: self.refresh(), delay)

    def refresh(self) -> svc.Insets:
        self._pending = None
        value = svc.read_overlap()
        if value is None:
            value = self._fallback() if self._fallback else svc.ZERO
        self.left, self.top, self.right, self.bottom = value.left, value.top, value.right, value.bottom
        return value
