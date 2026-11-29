"""Stage 6: Back handling shared with predictive back (opt-in), and system-bar icon contrast."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import backNav, systemBars  # noqa: E402
from patch_p4a import enable_predictive_back, patch_p4a  # noqa: E402

TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="test" android:icon="@drawable/icon">
        <activity android:name="MainActivity" />
    </application>
</manifest>
"""


# ---------------------------------------------------------------- back logic
@pytest.mark.parametrize("dialog,drawer,screen,expected", [
    (True, True, "SMS", "dialog"),             # a dialog always goes first
    (True, False, "Settings", "dialog"),
    (False, True, "Messages", "drawer"),
    (False, False, "Messages", "screen"),
    (False, False, "Logs", "screen"),
    (False, False, "SMS", None),               # home: the system leaves the app (and plays the back-to-home preview)
    (False, False, "Unknown", None),
])
def test_back_action(dialog, drawer, screen, expected):
    assert backNav.back_action(dialog, drawer, screen) == expected


def test_every_non_home_screen_goes_back_one_level():
    assert set(backNav.SCREENS_WITH_BACK) == {"Settings", "Logs", "Mesh", "System", "API", "Messages"}


def test_key_handler_and_predictive_back_share_one_decision():
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert "return self.perform_back()" in main
    assert main.count("back_nav.back_action(") == 2          # perform_back and back_would_navigate
    assert "self.predictive_back = PredictiveBack(self.back_would_navigate, self.perform_back)" in main
    assert "self.predictive_back.start()" in main


# ---------------------------------------------------------------- predictive back manager
class FakeApi:
    def __init__(self, available=True, fail=False):
        self._available, self.fail, self.events = available, fail, []

    def available(self):
        return self._available

    def register(self, perform):
        if self.fail:
            raise RuntimeError("boom")
        self.events.append("register")

    def unregister(self):
        self.events.append("unregister")


def _manager(api, state):
    pytest.importorskip("kivy")
    from ui.predictive_back import PredictiveBack
    return PredictiveBack(lambda: state["handle"], lambda: None, api=api)


def test_callback_is_registered_only_while_the_app_has_something_to_handle():
    api, state = FakeApi(), {"handle": False}
    pb = _manager(api, state)
    pb.refresh()
    assert api.events == []                                  # home screen: nothing registered, system back-to-home preview works
    state["handle"] = True
    pb.refresh(); pb.refresh()
    assert api.events == ["register"]                        # dialog / drawer / inner screen; no double registration
    state["handle"] = False
    pb.refresh(); pb.refresh()
    assert api.events == ["register", "unregister"]


def test_manager_is_inert_when_the_build_did_not_opt_in():
    api, state = FakeApi(available=False), {"handle": True}
    pb = _manager(api, state)
    assert pb.enabled() is False
    pb.refresh()
    assert api.events == []                                  # the existing key handler stays in charge


def test_registration_failure_never_raises():
    api, state = FakeApi(fail=True), {"handle": True}
    pb = _manager(api, state)
    pb.refresh()                                             # must not propagate


def test_manager_off_android_is_unavailable():
    pytest.importorskip("kivy")
    from ui.predictive_back import AndroidBackApi
    assert AndroidBackApi().available() is False


# ---------------------------------------------------------------- build flag
def test_enable_predictive_back_edits_only_the_application_tag_and_is_idempotent():
    out = enable_predictive_back(TEMPLATE)
    assert out.count('android:enableOnBackInvokedCallback="true"') == 1
    assert '<application android:enableOnBackInvokedCallback="true" android:label="test"' in out
    assert "<manifest " in out and "<activity android:name=\"MainActivity\" />" in out
    assert enable_predictive_back(out) == out


def _patch(tmp_path, monkeypatch, flag):
    tmpl_dir = tmp_path / "p4a" / "pythonforandroid" / "bootstraps" / "_sdl_common" / "build" / "templates"
    tmpl_dir.mkdir(parents=True)
    f = tmpl_dir / "AndroidManifest.tmpl.xml"
    f.write_text(TEMPLATE, encoding="utf-8")
    if flag:
        monkeypatch.setenv("OPENSMS_PREDICTIVE_BACK", "1")
    else:
        monkeypatch.delenv("OPENSMS_PREDICTIVE_BACK", raising=False)
    patch_p4a(str(tmp_path / "p4a"))
    return f.read_text(encoding="utf-8")


def test_default_build_does_not_opt_in(tmp_path, monkeypatch):
    out = _patch(tmp_path, monkeypatch, flag=False)
    assert "enableOnBackInvokedCallback" not in out and "FileProvider" in out


def test_flagged_build_opts_in_and_keeps_the_file_provider(tmp_path, monkeypatch):
    out = _patch(tmp_path, monkeypatch, flag=True)
    assert out.count("enableOnBackInvokedCallback") == 1 and "FileProvider" in out


def test_no_ci_workflow_enables_it_by_default():
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert "OPENSMS_PREDICTIVE_BACK" not in wf.read_text(encoding="utf-8"), wf.name


# ---------------------------------------------------------------- system-bar icons
def test_status_bar_icons_are_always_light_over_the_navy_bar_and_the_bottom_follows_the_theme():
    assert systemBars.icon_appearance("Light") == (False, True)
    assert systemBars.icon_appearance("Dark") == (False, False)


def test_icon_appearance_is_a_noop_off_android():
    assert systemBars.apply_icon_appearance("Light") is False
