"""Stage 5: reduced-effects policy, cheap purposeful motion, and the wiring (the opt-in test runs the real app)."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import motion as P  # noqa: E402
from ui import tokens as T  # noqa: E402


# ---------------------------------------------------------------- policy
@pytest.mark.parametrize("pref,low_ram,animator,transition,expected", [
    ("auto", False, 1.0, 1.0, False),
    ("auto", True, 1.0, 1.0, True),          # low-RAM device
    ("auto", False, 0.0, 1.0, True),         # system "animator duration scale" = off
    ("auto", False, 1.0, 0.0, True),         # system "transition animation scale" = off
    ("auto", False, None, None, False),      # signals unreadable -> keep normal motion
    ("on", False, 1.0, 1.0, True),           # the user's switch always wins
    ("off", True, 0.0, 0.0, False),
    ("garbage", False, 1.0, 1.0, False),     # unknown stored value behaves like auto
    ("garbage", True, 1.0, 1.0, True),
])
def test_should_reduce_truth_table(pref, low_ram, animator, transition, expected):
    assert P.should_reduce(pref, low_ram, animator, transition) is expected


def test_normalize_pref_and_defaults_off_android():
    assert P.normalize_pref(None) == "auto" and P.normalize_pref("on") == "on" and P.normalize_pref("x") == "auto"
    assert P.read_system() == (False, None, None)


# ---------------------------------------------------------------- motion is cheap and token-driven
def test_only_opacity_and_the_shared_pulse_are_animated_with_token_durations():
    src = (APP / "ui" / "motion.py").read_text(encoding="utf-8")
    animated = set(re.findall(r"Animation\((\w+)=", src))
    assert animated == {"opacity", "pulse"}, animated            # no layout/size/position animation
    assert not re.search(r"duration\s*=\s*\d", src), "durations must come from ui.tokens.DURATION"
    assert all(0.15 <= d <= 0.40 for d in T.DURATION.values())


def test_screens_have_no_ad_hoc_animations():
    for path in (APP / "screens").glob("*.py"):
        assert "Animation(" not in path.read_text(encoding="utf-8"), path.name


def test_the_expensive_ripple_stays_disabled():
    assert "disable_gpu_ripple()" in (APP / "main.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- wiring
def test_reduced_effects_wiring():
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert main.count('"motion": motion_policy.PREF_AUTO,') == 2                  # fresh config and reset
    assert 'motion_policy.normalize_pref(saved_config.get("motion"))' in main
    assert main.count("self.apply_motion()") >= 3                                  # start, resume, reset
    assert "self.root.ids.screen_manager.transition = self.motion.make_transition()" in main
    settings = (APP / "screens" / "settings.py").read_text(encoding="utf-8")
    assert "id: reduce_motion_sw" in settings and "app.toggle_reduce_motion(self, self.active)" in settings
    comp = (APP / "screens" / "components.py").read_text(encoding="utf-8")
    assert "opacity: app.motion.pulse" in comp and "acquire_pulse()" in comp and "release_pulse()" in comp


def test_the_screen_transition_is_a_fade_not_a_slide():
    src = (APP / "ui" / "motion.py").read_text(encoding="utf-8")
    assert "FadeTransition(duration=DURATION[\"medium\"])" in src and "NoTransition()" in src
    assert "SlideTransition" not in src


@pytest.mark.skipif(os.environ.get("OPENSMS_UI_TESTS") != "1", reason="set OPENSMS_UI_TESTS=1 (needs xvfb-run, Kivy, KivyMD)")
def test_real_app_reduced_effects_behaviour():
    if not shutil.which("xvfb-run"):
        pytest.skip("xvfb-run not installed")
    pytest.importorskip("kivymd")
    r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", sys.executable, str(ROOT / "tools" / "motion_check.py")],
                       cwd=APP, env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, (r.stdout + r.stderr)[-2500:]
