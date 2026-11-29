"""
Motion check: runs the real app headless and verifies the reduced-effects behaviour end to end.

    cd app && xvfb-run -a python3 ../tools/motion_check.py        (exit code 1 when a check fails)

Checks: fade transition (0.25 s) normally; instant switch when reduced (low-RAM device, animations off in system
settings, or the user switch); the loading shimmer runs only while skeleton rows exist and never when reduced; the
switch is persisted.
"""
import json
import os
import sys
import tempfile
import time

home = tempfile.mkdtemp(prefix="opensms-motion-")
os.environ.update(KIVY_NO_ARGS="1", OPENSMS_ALLOW_SIMULATION="1", HOME=home, XDG_DATA_HOME=home)
sys.path.insert(0, os.getcwd())
from kivy.config import Config  # noqa: E402
Config.set("graphics", "width", "360"); Config.set("graphics", "height", "800")
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivymd.uix.navigationbar import MDNavigationBar  # noqa: E402
import kivymd.uix.navigationdrawer.navigationdrawer as nd  # noqa: E402
_o = nd.MDNavigationLayout.add_widget
nd.MDNavigationLayout.add_widget = lambda self, w, index=0, canvas=None: (
    FloatLayout.add_widget(self, w, index, canvas) if isinstance(w, MDNavigationBar) else _o(self, w, index, canvas))
import main as M  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.uix.screenmanager import FadeTransition, NoTransition  # noqa: E402
from services import motion as policy  # noqa: E402
from screens.components import SkeletonRow, EmptyState  # noqa: E402
from kivymd.uix.boxlayout import MDBoxLayout  # noqa: E402

out, checks = {}, {}


def check(name, cond):
    checks[name] = bool(cond)


class T(M.OpenSmsApp):
    def on_start(self):
        super().on_start()
        Clock.schedule_once(self.run_checks, 2.0)

    def system(self, low_ram=False, animator=1.0, transition=1.0):
        policy.read_system = lambda: (low_ram, animator, transition)
        import ui.motion as um
        um.policy.read_system = policy.read_system

    def run_checks(self, dt):
        sm = self.root.ids.screen_manager
        m = self.motion
        # --- normal device
        self.system()
        self.config_template["motion"] = "auto"; self.apply_motion()
        check("normal: not reduced", not m.reduced)
        check("normal: fade transition 0.25 s", isinstance(sm.transition, FadeTransition) and abs(sm.transition.duration - 0.25) < 1e-6)
        box = MDBoxLayout(orientation="vertical")
        rows = [SkeletonRow() for _ in range(3)]
        for r in rows:
            box.add_widget(r)
        self.root.add_widget(box)           # parents the rows -> shimmer starts
        check("shimmer starts with the first skeleton row", m._pulse_users == 3 and m._pulse_anim is not None)
        samples = []
        def sample(d): samples.append(round(m.pulse, 2))
        for i in range(30):                 # 3 s: a loaded machine can stall the first frames, the cycle is only 0.8 s
            Clock.schedule_once(sample, 0.1 * i)
        Clock.schedule_once(lambda d: self.after_sampling(box, rows, samples), 3.2)

    def after_sampling(self, box, rows, samples):
        m = self.motion
        out["pulse_samples"] = samples
        check("shimmer actually animates (opacity varies, stays within 0.55..1.0)", min(samples) < 0.9 and min(samples) >= 0.54 and max(samples) <= 1.0)
        check("rows follow the shared pulse", all(abs(r.opacity - m.pulse) < 0.2 for r in rows))
        box.clear_widgets()                 # list loaded -> skeletons removed
        check("shimmer stops when the last skeleton is removed", m._pulse_users == 0 and m._pulse_anim is None and m.pulse == 1.0)
        # --- reduced: low-RAM device (automatic)
        self.system(low_ram=True); self.apply_motion()
        check("low-RAM device reduces effects", m.reduced and isinstance(self.root.ids.screen_manager.transition, NoTransition))
        # --- reduced: system animations off
        self.system(animator=0.0); self.apply_motion()
        check("system animation scale 0 reduces effects", m.reduced)
        self.system(animator=1.0, transition=0.0); self.apply_motion()
        check("system transition scale 0 reduces effects", m.reduced)
        # --- user switch
        self.system(); self.apply_motion()
        check("back to normal when the device signals clear", not m.reduced)
        sw = self.root.ids.settings_scr.ids.reduce_motion_sw
        self.toggle_reduce_motion(sw, True)
        check("user switch: reduced + instant screen change + saved", m.reduced and self.config_template["motion"] == "on"
              and isinstance(self.root.ids.screen_manager.transition, NoTransition))
        box2 = MDBoxLayout(orientation="vertical"); r2 = SkeletonRow(); box2.add_widget(r2); self.root.add_widget(box2)
        check("reduced: shimmer never starts", m._pulse_anim is None and m.pulse == 1.0)
        es = EmptyState(title="x"); box2.add_widget(es)
        check("reduced: empty state appears without a fade", es.opacity == 1)
        self.toggle_reduce_motion(sw, False)
        check("switch off returns to automatic", self.config_template["motion"] == "auto" and not m.reduced)
        out["checks"] = checks
        out["ok"] = all(checks.values())
        print("RESULT " + json.dumps(out))
        os._exit(0 if out["ok"] else 1)


T().run()
