"""Stage 3: design tokens (grid, motion, WCAG AA contrast) and the rule that colours live in ui/tokens.py only."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from ui import tokens as T  # noqa: E402

AA = 4.5


# ---------------------------------------------------------------- grid, shape, motion
def test_spacing_is_a_4dp_grid_and_radii_are_on_the_grid():
    assert all(v % 4 == 0 for v in T.SPACING.values()), T.SPACING
    assert all(v % 4 == 0 for v in T.RADIUS.values()), T.RADIUS
    assert list(T.SPACING.values()) == sorted(T.SPACING.values())


def test_motion_stays_between_150_and_400_ms():
    assert all(0.15 <= d <= 0.40 for d in T.DURATION.values()), T.DURATION
    assert T.MIN_TOUCH_TARGET == 48


# ---------------------------------------------------------------- palette shape
def test_light_and_dark_define_the_same_valid_tokens():
    assert set(T.FIELDS) == {f for f in T.FIELDS}
    for pal in (T.LIGHT, T.DARK):
        for name in T.FIELDS:
            v = getattr(pal, name)
            assert len(v) == 4 and all(0 <= c <= 1 for c in v), (name, v)
    assert T.palette("Dark") is T.DARK and T.palette("Light") is T.LIGHT and T.palette("anything") is T.LIGHT


# ---------------------------------------------------------------- WCAG AA contrast
TONES = ("success", "warning", "error", "info", "neutral")


@pytest.mark.parametrize("style", ["Light", "Dark"])
@pytest.mark.parametrize("tone", TONES)
def test_semantic_text_colours_meet_aa_on_every_background_they_sit_on(style, tone):
    pal, surface = T.palette(style), T.SURFACE[style]
    fg = getattr(pal, tone)[:3]
    backgrounds = {"surface": surface,
                   "card": T.composite(pal.card, surface),
                   "card_raised": T.composite(pal.card_raised, surface),
                   "header": T.composite(pal.header, surface)}
    if tone != "neutral":
        backgrounds["own tile"] = T.composite(getattr(pal, tone + "_bg"), surface)
    for where, bg in backgrounds.items():
        assert T.contrast(fg, bg) >= AA, f"{style} {tone} on {where}: {T.contrast(fg, bg):.2f}"


@pytest.mark.parametrize("name", ["go", "stop", "danger", "neutral_solid"])
def test_solid_action_colours_carry_white_text_at_aa(name):
    for pal in (T.LIGHT, T.DARK):
        assert T.contrast(getattr(pal, name)[:3], (1, 1, 1)) >= AA, name


@pytest.mark.parametrize("style", ["Light", "Dark"])
@pytest.mark.parametrize("key", list(T.STATUS_TONE))
def test_every_message_status_colour_is_readable_in_both_themes(style, key):
    pal, surface = T.palette(style), T.SURFACE[style]
    c = T.status_color(key, style)[:3]
    assert T.contrast(c, T.composite(pal.card, surface)) >= AA


def test_status_info_follows_the_theme():
    from services import uiFormat as U
    assert U.status_info("failed", "Dark")["color"] != U.status_info("failed", "Light")["color"]
    assert U.status_info("failed")["color"] == tuple(T.LIGHT.error)
    assert U.status_info("weird")["label"] == "Weird"


# ---------------------------------------------------------------- tokens are referenced correctly, colours live in one place
SOURCES = [APP / "main.py", APP / "main_layout.kv", *(APP / "screens").glob("*.py"), *(APP / "services").glob("*.py")]


def test_every_ui_token_referenced_in_kv_and_python_exists():
    ref = re.compile(r"(?:\bapp|\bself|get_running_app\(\))\.ui\.([a-z_]+)\b")   # token uses only; `from ui.<module> import` is not one
    unknown = []
    for f in SOURCES:
        for name in ref.findall(f.read_text(encoding="utf-8")):
            if name not in T.FIELDS and name not in ("apply",):
                unknown.append((f.name, name))
    assert not unknown, unknown


UI_SOURCES = [APP / "main.py", APP / "main_layout.kv", *(APP / "screens").glob("*.py")]
COLOUR_LITERAL = re.compile(r"[\[(]\s*[01]?\.?\d+\s*,\s*[01]?\.?\d+\s*,\s*[01]?\.?\d+(?:\s*,\s*[01]?\.?\d+)?\s*[\])]")
PLACEHOLDERS = {"[0.5, 0.5, 0.5, 1]", "[0.1, 0.1, 0.1, 0.1]", "[0, 0, 0, 0]"}      # property defaults that are always overwritten


def test_no_new_hard_coded_colours_outside_the_token_module():
    offenders = []
    for f in UI_SOURCES:   # UI layer only: services legitimately contain tuples such as version numbers
        if f.name == "kivymd_patch.py":
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            for m in COLOUR_LITERAL.finditer(line):
                if m.group(0) not in PLACEHOLDERS:
                    offenders.append(f"{f.name}:{n}: {m.group(0)}")
    assert not offenders, "colours belong in app/ui/tokens.py:\n" + "\n".join(offenders)


def test_no_named_colour_strings_for_text():
    bad = []
    for f in SOURCES:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r'text_color="(red|green|orange|blue|yellow)"', line):
                bad.append(f"{f.name}:{n}")
    assert not bad, bad


# ---------------------------------------------------------------- Kivy bridge (runs where Kivy is installed)
def test_bridge_exposes_tokens_and_switches_with_the_theme():
    pytest.importorskip("kivy")
    from ui.bridge import UiTokens
    t = UiTokens("Light")
    seen = []
    t.bind(success=lambda inst, v: seen.append(list(v)))
    assert list(t.success) == list(T.LIGHT.success)
    t.apply("Dark")
    assert list(t.success) == list(T.DARK.success) and len(seen) == 1
