"""Dynamic colour (Material You): availability, persistence wiring, and (opt-in) the real colour-scheme checks."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import dynamicColor as DC  # noqa: E402


def test_supported_from_android_12_only():
    assert DC.supported(31) and DC.supported(35)
    assert not DC.supported(30) and not DC.supported(24) and not DC.supported(None)


def test_not_android_means_not_supported():
    assert DC.android_sdk_int() is None and DC.is_supported() is False


def test_dynamic_colour_is_off_by_default_and_persisted():
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert main.count('"dynamic_color": False,') == 2                       # fresh config and reset-to-defaults
    assert 'self.config_template["dynamic_color"] = bool(saved_config.get("dynamic_color", False))' in main
    # every start and every reset re-applies it, guarded by the platform check
    assert main.count("self.apply_dynamic_color()") >= 2
    assert "dynamic_color.is_supported()" in main
    assert "self.theme_cls.on_colors = self._on_scheme_changed" in main


def test_settings_row_exists_and_is_wired():
    kv = (APP / "screens" / "settings.py").read_text(encoding="utf-8")
    assert "id: dynamic_color_sw" in kv and "app.toggle_dynamic_color(self, self.active)" in kv
    assert "Match wallpaper colours" in kv


def test_fixed_tokens_stay_fixed_under_a_dynamic_scheme():
    bridge = (APP / "ui" / "bridge.py").read_text(encoding="utf-8")
    # only the card tints follow the wallpaper; app bar, semantic and action colours keep their verified values
    assert 'for name in ("card", "card_raised", "header"):' in bridge
    assert "app_bar" not in bridge.split("_follow_dynamic_scheme")[1]


@pytest.mark.skipif(os.environ.get("OPENSMS_UI_TESTS") != "1", reason="set OPENSMS_UI_TESTS=1 (needs xvfb-run, Kivy, KivyMD, Pillow)")
def test_scheme_changes_and_contrast_holds_for_nine_wallpapers():
    if not shutil.which("xvfb-run"):
        pytest.skip("xvfb-run not installed")
    pytest.importorskip("kivymd")
    pytest.importorskip("PIL")
    r = subprocess.run(["xvfb-run", "-a", sys.executable, str(ROOT / "tools" / "dynamic_color_check.py")], cwd=APP,
                       env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, (r.stdout + r.stderr)[-2500:]
