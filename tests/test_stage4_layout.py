"""Stage 4: layout rules for the redesigned screens (48 dp targets, 4 dp grid, shared components, no overflow)."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
SCREENS = sorted((APP / "screens").glob("*.py"))


def _kv_button_blocks(text):
    """Yield (line_no, own_property_lines) for every `MDButton:` declaration in a KV string."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)MDButton:\s*$", line)
        if not m:
            continue
        indent, props = m.group(1), []
        for j in range(i + 1, len(lines)):
            nxt = lines[j]
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= len(indent):
                break
            if re.match(r"^" + indent + r"    [A-Z]", nxt):   # first child widget ends the property list
                break
            props.append(nxt.strip())
        yield i + 1, props


@pytest.mark.parametrize("path", SCREENS, ids=lambda p: p.name)
def test_every_kv_declared_button_sets_its_own_height(path):
    missing = [n for n, props in _kv_button_blocks(path.read_text(encoding="utf-8"))
               if not any(p.startswith(("height:", "adaptive_height:")) for p in props)]
    assert not missing, f"{path.name}: MDButton at lines {missing} has no explicit height (default is 40 dp, below the 48 dp rule)"


def test_kv_button_heights_use_the_touch_token_not_small_literals():
    bad = []
    for path in SCREENS:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = re.match(r"^\s+height:\s*dp\((\d+)\)\s*$", line)
            if m and int(m.group(1)) in range(24, 48):
                bad.append(f"{path.name}:{n}: {line.strip()}")
    # chips built in Python must also meet the rule
    assert "height=dp(48)" in (APP / "screens" / "messages.py").read_text(encoding="utf-8")
    assert not bad, bad


def test_home_screen_is_on_the_4dp_grid():
    text = (APP / "screens" / "mainScr.py").read_text(encoding="utf-8")
    off_grid = [n for n in re.findall(r"dp\((\d+)\)", text) if int(n) % 4]
    assert not off_grid, f"off-grid dp values on Home: {off_grid}"


def test_home_uses_the_shared_components_instead_of_copied_blocks():
    text = (APP / "screens" / "mainScr.py").read_text(encoding="utf-8")
    assert text.count("MetricTile:") == 3 and "StatusBadge:" in text
    assert "Sent Today Dashlet" not in text and "Queue Depth Dashlet" not in text
    assert "ts_chip_lbl" in text and "ts_chip_lbl" in (APP / "main.py").read_text(encoding="utf-8")  # id main.py updates


def test_responsive_grids_replace_fixed_rows_that_clipped_at_320dp():
    api = (APP / "screens" / "apiKeys.py").read_text(encoding="utf-8")
    mesh = (APP / "screens" / "tailscaleScr.py").read_text(encoding="utf-8")
    home = (APP / "screens" / "mainScr.py").read_text(encoding="utf-8")
    assert "cols: 2 if root.width >= dp(340) * FS else 1" in api
    assert "cols: 3 if root.width >= dp(360) * FS else 1" in mesh
    assert home.count("cols: 2 if root.width >=") == 2 and home.count("* FS else 1") == 2


# ---------------------------------------------------------------- opt-in: run the real app headless
@pytest.mark.skipif(os.environ.get("OPENSMS_UI_TESTS") != "1", reason="set OPENSMS_UI_TESTS=1 (needs xvfb-run, Kivy, KivyMD)")
def test_real_app_has_no_small_buttons_or_overflow_at_common_widths():
    if not shutil.which("xvfb-run"):
        pytest.skip("xvfb-run not installed")
    pytest.importorskip("kivymd")
    env = dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1")
    r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1080x1920x24", sys.executable, str(ROOT / "tools" / "ui_layout_check.py"),
                        "--widths", "412", "360", "320", "--seed", "--screens", "SMS", "Messages", "Messages-filtered", "API", "System", "Mesh", "Settings", "Logs", "Drawer", "--dialogs", "ALL", "--fail"], cwd=APP, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:]
    assert "BAD" not in r.stdout


def test_list_rows_wrap_and_grow_instead_of_truncating_setting_names():
    src = (APP / "ui" / "kv.py").read_text(encoding="utf-8")
    assert "<BaseListItemText>" in src and "shorten: False" in src
    assert "<MDListItem>" in src and "text_container.minimum_height" in src



def _kv_text(path):
    m = re.search(r"Builder\.load_string\(\'\'\'(.*?)\'\'\'\)", path.read_text(encoding="utf-8"), re.S)
    return m.group(1) if m else ""


def test_messages_kv_is_on_the_grid_and_toolbar_buttons_meet_the_touch_target():
    kv = _kv_text(APP / "screens" / "messages.py")
    assert kv, "could not find the Messages KV block"
    off_grid = [n for n in re.findall(r"dp\((\d+)\)", kv) if int(n) % 4]
    assert not off_grid, off_grid
    assert kv.count("size: TOUCH, TOUCH") == 3                          # refresh / export / compose
    assert 'orientation: "horizontal" if root.width >= dp(400) * FS else "vertical"' in kv   # search never sits under the buttons
    assert "row_text.minimum_height" in kv                               # rows grow with large fonts


def test_shared_empty_state_has_an_action_and_no_property_is_named_on_something():
    comp = (APP / "screens" / "components.py").read_text(encoding="utf-8")
    assert "action_text" in comp and "action_callback" in comp
    # Kivy treats `on_<name>=` keyword arguments as event bindings, so a property called on_<name> silently never gets its value
    assert not re.search(r"^\s+on_\w+\s*=\s*\w*Property\(", comp, re.M)
    msgs = (APP / "screens" / "messages.py").read_text(encoding="utf-8")
    assert "action_callback=self.reload" in msgs and "action_callback=self.clear_filters" in msgs


def test_api_keys_kv_is_on_the_grid_and_states_have_actions():
    path = APP / "screens" / "apiKeys.py"
    kv = _kv_text(path)
    assert not [n for n in re.findall(r"dp\((\d+)\)", kv) if int(n) % 4]
    src = path.read_text(encoding="utf-8")
    assert "action_callback=self.reload" in src and "action_callback=self.show_create_dialog" in src
    assert "MDButton(MDButtonText(text=\"Retry\")" not in src          # hand-built retry button replaced by the shared state


def test_python_built_buttons_get_the_48dp_target_from_one_class_rule():
    kv = (APP / "ui" / "kv.py").read_text(encoding="utf-8")
    assert "<MDButton>" in kv and "height: TOUCH" in kv


def test_runtime_style_changes_go_through_the_label_refresh_helper():
    # `button.style = ...` at runtime leaves the label colour of the old style (invisible text on a filled chip)
    offenders = []
    for path in SCREENS:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.style\s*=\s*\"", line) and "set_button_style" not in line:
                offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert not offenders, offenders
    helper = (APP / "ui" / "widgets.py").read_text(encoding="utf-8")
    assert 'theme_text_color = "Custom"' in helper and 'theme_text_color = "Primary"' in helper


def test_dialogs_with_three_or_more_actions_use_the_wrapping_grid():
    dlg = (APP / "ui" / "dialogs.py").read_text(encoding="utf-8")
    assert "MDGridLayout" in dlg and "cols" in dlg
    assert "stacked_actions(" in (APP / "main.py").read_text(encoding="utf-8")
    assert "stacked_actions(buttons_list)" in (APP / "screens" / "messages.py").read_text(encoding="utf-8")


def test_mesh_card_tint_reflects_the_embedded_node_state():
    kv = (APP / "screens" / "tailscaleScr.py").read_text(encoding="utf-8")
    # connected = green, available-but-off = neutral, not in this build = amber (never green for a missing feature)
    assert "app.ui.success_bg if root.emb_connected else (app.ui.card if root.emb_available else app.ui.warning_bg)" in kv


def test_app_bar_title_drops_its_prefix_on_narrow_phones_instead_of_wrapping():
    kv = (APP / "main_layout.kv").read_text(encoding="utf-8")
    assert "if root.width >= dp(360) * FS else app.screen_title.split(" in kv


def test_switches_use_tokens_not_named_colours():
    for path in SCREENS:
        text = path.read_text(encoding="utf-8")
        assert 'track_color_active: "green"' not in text and 'icon_active_color: "green"' not in text, path.name
    assert "track_color_active: app.ui.go" in (APP / "screens" / "settings.py").read_text(encoding="utf-8")
