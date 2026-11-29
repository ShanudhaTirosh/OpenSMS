"""Stage 6: large system fonts (up to 200 %), tested through the font-scale-aware layout rules."""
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

from ui import tokens as T  # noqa: E402

UI_FILES = [APP / "main.py", APP / "main_layout.kv", *(APP / "screens").glob("*.py")]


@pytest.mark.parametrize("system,expected", [(1.0, 1.0), (0.85, 1.0), (1.15, 1.15), (1.3, 1.3), (1.5, 1.3), (2.0, 1.3)])
def test_control_font_factor_is_the_system_scale_capped_at_130_percent(system, expected):
    assert T.control_font_factor(system) == expected


def test_every_width_threshold_in_the_ui_scales_with_the_font():
    """A `root.width >= dp(N)` switch between one and several columns must also move with the font scale."""
    bad = []
    for path in UI_FILES:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in re.finditer(r"root\.width\s*>=\s*dp\((\d+)\)(?!\s*\*\s*FS)", line):
                if m.group(1) != "96":           # MetricTile's own value-size switch is relative to the tile, not the screen
                    bad.append(f"{path.name}:{n}: {m.group(0)}")
    assert not bad, bad
    for rel in ("ui/dialogs.py",):
        assert "control_font_factor()" in (APP / rel).read_text(encoding="utf-8")


def test_control_labels_and_icons_are_capped_in_one_place():
    kv = (APP / "ui" / "kv.py").read_text(encoding="utf-8")
    for widget in ("MDButtonText", "MDNavigationItemLabel", "MDNavigationItemIcon", "MDButtonIcon", "MDTopAppBarTitle",
                   "MDListItemHeadlineText", "MDListItemSupportingText", "MDTextFieldHintText"):
        assert f"<{widget}>:" in kv, widget
    assert "dp(1.3)" not in kv and kv.count("* 1.3") >= 6
    assert "cap_font_on_change" in kv and "cap_font_soon" in kv


def test_hint_cap_rescales_only_when_the_system_font_is_above_the_cap(monkeypatch):
    pytest.importorskip("kivy")
    from ui import widgets as W

    class Fake:
        font_size = 0

    f = Fake()
    import types
    monkeypatch.setattr(W, "Metrics", types.SimpleNamespace(fontscale=2.0))
    W.cap_font_on_change(f, 32.0)
    assert abs(f.font_size - 32.0 * 1.3 / 2.0) < 1e-6                     # 2.0x asked for, 1.3x shown
    monkeypatch.setattr(W, "Metrics", types.SimpleNamespace(fontscale=1.2))
    f.font_size = 0
    W.cap_font_on_change(f, 19.2)
    assert f.font_size == 0                                              # below the cap: untouched
    monkeypatch.setattr(W, "Metrics", types.SimpleNamespace(fontscale=2.0))
    f._font_cap_guard = True
    f.font_size = 7
    W.cap_font_on_change(f, 32.0)
    assert f.font_size == 7                                              # re-entrant call is ignored


def test_maintenance_actions_are_wrapping_list_rows_not_fixed_width_buttons():
    src = (APP / "screens" / "system.py").read_text(encoding="utf-8")
    assert "MDListItem(MDListItemLeadingIcon(icon=icon), MDListItemHeadlineText(text=text)" in src


@pytest.mark.skipif(os.environ.get("OPENSMS_UI_TESTS") != "1", reason="set OPENSMS_UI_TESTS=1 (needs xvfb-run, Kivy, KivyMD)")
@pytest.mark.parametrize("fontscale", ["1.3", "2.0"])
def test_real_app_fits_at_large_font_scales(fontscale):
    if not shutil.which("xvfb-run"):
        pytest.skip("xvfb-run not installed")
    pytest.importorskip("kivymd")
    r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", sys.executable, str(ROOT / "tools" / "ui_layout_check.py"),
                        "--widths", "360", "320", "--seed", "--fontscale", fontscale, "--fail", "--screens", "SMS", "Messages",
                        "Messages-filtered", "API", "System", "Mesh", "Settings", "Logs", "Drawer", "--dialogs", "ALL"],
                       cwd=APP, env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"), capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stdout[-3000:]
    assert "BAD" not in r.stdout
