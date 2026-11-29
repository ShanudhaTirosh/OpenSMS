"""Stage 6: edge-to-edge. The padding comes from the measured overlap of the window with the system bars / cutout."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import insets as I  # noqa: E402


def test_no_overlap_when_the_window_is_already_inset():
    # Android <= 14, window below the status bar and above the nav bar: system insets exist but nothing overlaps
    system = I.Insets(0, 72, 0, 96)
    surface = (0, 72, 1080, 2400 - 96)
    assert I.overlap(system, surface, (1080, 2400)) == I.ZERO


def test_full_overlap_when_the_window_is_edge_to_edge():
    # Android 15 targeting API 35: the surface fills the whole window
    system = I.Insets(0, 72, 0, 96)
    assert I.overlap(system, (0, 0, 1080, 2400), (1080, 2400)) == I.Insets(0, 72, 0, 96)


def test_partial_overlap_and_side_cutouts():
    # status bar already respected (top ok) but a landscape cutout covers the left and right edges
    system = I.Insets(90, 40, 90, 0)
    assert I.overlap(system, (0, 40, 2400, 1080), (2400, 1080)) == I.Insets(90, 0, 90, 0)
    # surface already inset on the left only
    assert I.overlap(system, (90, 0, 2400, 1080), (2400, 1080)) == I.Insets(0, 40, 90, 0)


def test_overlap_never_goes_negative():
    assert I.overlap(I.Insets(10, 10, 10, 10), (50, 50, 950, 1950), (1000, 2000)) == I.ZERO


@pytest.mark.parametrize("value,expected", [("0,72,0,96", I.Insets(0, 72, 0, 96)), ("1, 2 ,3,4", I.Insets(1, 2, 3, 4)),
                                            ("-5,0,0,0", I.Insets(0, 0, 0, 0)), ("1,2,3", None), ("a,b,c,d", None), (None, None)])
def test_parse_fake(value, expected):
    assert I.parse_fake(value) == expected


def test_reader_uses_the_simulation_override_and_is_zero_off_android(monkeypatch):
    monkeypatch.setenv(I.FAKE_ENV, "0,48,0,64")
    assert I.read_overlap() == I.Insets(0, 48, 0, 64)
    monkeypatch.delenv(I.FAKE_ENV)
    assert I.read_overlap() == I.ZERO


def test_wiring():
    main = (APP / "main.py").read_text(encoding="utf-8")
    kv = (APP / "main_layout.kv").read_text(encoding="utf-8")
    assert "self.insets = WindowInsets(fallback=self._legacy_insets)" in main
    assert main.count("self.insets.refresh_soon(") >= 2                      # start and resume
    assert "padding: app.insets.left, app.insets.top, app.insets.right, app.insets.bottom" in kv
    assert "main_scr_box.bottom_pad" not in kv and "top_pad" not in kv        # the fixed status-bar guess is gone
    # the layouts inside the padded box follow it (KivyMD's navigation layout and the bar ignored the padding before)
    assert "pos: self.parent.x, self.parent.y" in kv and 'pos_hint: {"x": 0, "y": 0}' in kv
    assert "app.insets.top" in kv and "app.insets.bottom" in kv                # bar colours continue under the system bars


@pytest.mark.skipif(os.environ.get("OPENSMS_UI_TESTS") != "1", reason="set OPENSMS_UI_TESTS=1 (needs xvfb-run, Kivy, KivyMD)")
@pytest.mark.parametrize("width,height,insets", [("360", "860", "0,72,0,96"), ("720", "360", "80,0,80,48")])
def test_real_app_keeps_clear_of_simulated_system_bars(width, height, insets):
    if not shutil.which("xvfb-run"):
        pytest.skip("xvfb-run not installed")
    pytest.importorskip("kivymd")
    r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", sys.executable, str(ROOT / "tools" / "ui_layout_check.py"),
                        "--widths", width, "--height", height, "--insets", insets, "--seed", "--fail",
                        "--screens", "SMS", "Messages", "API", "System", "Mesh", "Settings", "Logs"],
                       cwd=APP, env=dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1"), capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:]
