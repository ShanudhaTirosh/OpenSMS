"""
Motion for the Kivy UI: purposeful, cheap, and switched off when the device or the user asks for it.

  * only `opacity` is animated (no layout changes, no per-frame redraw of large areas)
  * durations come from ui.tokens.DURATION (150-400 ms); the loading shimmer is one shared 0.4 s + 0.4 s pulse
  * `reduced` is true on low-RAM devices, when system animations are off, or when the user chose reduced effects:
    then screens switch instantly, skeletons stay still and nothing fades
"""
from kivy.animation import Animation
from kivy.event import EventDispatcher
from kivy.properties import BooleanProperty, NumericProperty
from kivy.uix.screenmanager import FadeTransition, NoTransition

from services import motion as policy
from ui.tokens import DURATION, EASING


class Motion(EventDispatcher):
    reduced = BooleanProperty(False)
    pulse = NumericProperty(1.0)          # shared by every skeleton row: opacity 1.0 <-> 0.55

    def __init__(self, **kw):
        super().__init__(**kw)
        self._pulse_users = 0
        self._pulse_anim = None

    # ------------------------------------------------------------ policy
    def refresh(self, pref: str = policy.PREF_AUTO) -> bool:
        low_ram, animator, transition = policy.read_system()
        self.reduced = policy.should_reduce(pref, low_ram, animator, transition)
        if self.reduced:
            self._stop_pulse()
        elif self._pulse_users:
            self._start_pulse()
        return self.reduced

    def make_transition(self):
        """Screen change: a short cross-fade (opacity only), or an instant switch when effects are reduced."""
        return NoTransition() if self.reduced else FadeTransition(duration=DURATION["medium"])

    # ------------------------------------------------------------ fade-in for things that appear
    def fade_in(self, widget, name: str = "short") -> None:
        if self.reduced or widget is None:
            return
        widget.opacity = 0
        Animation(opacity=1, duration=DURATION[name], t=EASING["enter"]).start(widget)

    # ------------------------------------------------------------ shared loading shimmer
    def acquire_pulse(self) -> None:
        self._pulse_users += 1
        if self._pulse_users == 1:
            self._start_pulse()

    def release_pulse(self) -> None:
        self._pulse_users = max(0, self._pulse_users - 1)
        if self._pulse_users == 0:
            self._stop_pulse()

    def _start_pulse(self) -> None:
        if self.reduced or self._pulse_anim is not None:
            return
        half = DURATION["long"]           # 0.4 s down, 0.4 s up
        self._pulse_anim = (Animation(pulse=0.55, duration=half, t="in_out_sine")
                            + Animation(pulse=1.0, duration=half, t="in_out_sine"))
        self._pulse_anim.repeat = True
        self._pulse_anim.start(self)

    def _stop_pulse(self) -> None:
        if self._pulse_anim is not None:
            self._pulse_anim.cancel(self)
            self._pulse_anim = None
        self.pulse = 1.0
