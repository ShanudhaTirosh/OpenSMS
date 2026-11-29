"""Makes the spacing / shape / touch-target tokens available inside KV rules as globals (SP_LG, R_MD, TOUCH ...) and
registers the few class-wide KV rules that make KivyMD widgets behave on narrow screens and with large system fonts."""
from kivy.lang import Builder

from ui.tokens import MIN_TOUCH_TARGET, RADIUS, SPACING, control_font_factor

_registered = False


def register() -> None:
    global _registered
    if _registered:
        return
    lines = ["#:import dp kivy.metrics.dp", "#:import sp kivy.metrics.sp", "#:import Window kivy.core.window.Window",
             "#:import cap_font_on_change ui.widgets.cap_font_on_change",
             "#:import cap_font_soon ui.widgets.cap_font_soon"]
    lines.append(f"#:set FS {control_font_factor()}")   # how much button / field labels grow (capped), for width thresholds
    lines += [f"#:set SP_{k.upper()} dp({v})" for k, v in SPACING.items()]
    lines += [f"#:set R_{k.upper()} dp({v})" for k, v in RADIUS.items()]
    lines.append(f"#:set TOUCH dp({MIN_TOUCH_TARGET})")
    lines += [
        "",
        "# Buttons built in Python (dialog actions, chips) get the 48 dp touch target too; KV instances and explicit",
        "# height= arguments still win, and KivyMD's own default is 40 dp.",
        "<MDButton>:",
        "    height: TOUCH",
        "",
        "# Large system fonts: KivyMD button and field labels cannot wrap, so they stop growing at 130 % of the normal",
        "# size (Material's own guidance for the bottom bar); body text, headings and list rows scale to the full size.",
        "<MDButtonText>:",
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(14), dp(14) * 1.3)",
        "<MDTextFieldHintText>:",
        "    on_font_size: cap_font_on_change(self, args[1])",
        "    on_kv_post: cap_font_soon(self)",
        "",
        "<MDNavigationItemLabel>:",
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(12), dp(12) * 1.3)",
        "<MDNavigationItemIcon>:",
        "    size: min(sp(24), dp(24) * 1.3), min(sp(24), dp(24) * 1.3)",
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(24), dp(24) * 1.3)",
        "<MDButtonIcon>:",                       # the icon box is a fixed 18 dp: a glyph that scales with the font would overlap the label
        "    font_size: dp(20)",
        "<MDTopAppBarTitle>:",
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(22), dp(22) * 1.3)",
        "<MDListItemHeadlineText>:",              # list text scales further than controls, but not so far that words break mid-word
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(16), dp(16) * 1.3)",
        "<MDListItemSupportingText>:",
        '    theme_font_size: "Custom"',
        "    font_size: min(sp(14), dp(14) * 1.3)",
        "",
        '# List-item text wraps instead of ending in "..." (KivyMD shortens it by default, which hides setting names on',
        "# narrow phones) and the row grows with the wrapped text (KivyMD fixes it at 56/72/88 dp by line count).",
        "<BaseListItemText>:",
        "    shorten: False",
        "<MDListItem>:",
        "    height: (max({0: dp(100), 1: dp(56), 2: dp(72), 3: dp(88)}.get(len(self.ids.text_container.children), dp(56)), "
        "self.ids.text_container.minimum_height + dp(24))) if ('text_container' in self.ids) else dp(56)",
    ]
    Builder.load_string("\n".join(lines) + "\n")
    _registered = True


register()
