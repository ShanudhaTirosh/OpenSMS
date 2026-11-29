"""
Dynamic colour check: builds a Material You scheme from nine synthetic wallpapers (red ... white) and verifies that
  * KivyMD's scheme really changes for each wallpaper and returns to the default palette when switched off, and
  * every semantic text colour keeps WCAG AA (4.5:1) on all card tints derived from the scheme, light and dark.

    cd app && xvfb-run -a python3 ../tools/dynamic_color_check.py      (exit code 1 when a check fails)
"""
import os, sys, json, tempfile
os.environ["KIVY_NO_ARGS"] = "1"; sys.path.insert(0, ".")
from PIL import Image
from kivymd.app import MDApp
from kivy.clock import Clock
from kivy.uix.widget import Widget
from ui.bridge import UiTokens
from ui.tokens import contrast, composite
SEEDS = {"red": (220, 40, 40), "green": (40, 180, 70), "blue": (40, 90, 220), "yellow": (240, 200, 30),
         "purple": (150, 60, 200), "teal": (20, 150, 150), "gray": (120, 120, 120), "black": (10, 10, 10), "white": (245, 245, 245)}
out = {}
class A(MDApp):
    def build(self):
        self.theme_cls.primary_palette = "Blue"
        self.ui = UiTokens("Light")
        events = []
        self.theme_cls.on_colors = lambda: events.append(1)
        base_primary = list(self.theme_cls.primaryColor)
        for name, rgb in SEEDS.items():
            path = os.path.join(tempfile.gettempdir(), f"opensms_wall_{name}.png"); Image.new("RGB", (64, 64), rgb).save(path)
            self.theme_cls.path_to_wallpaper = path
            self.theme_cls.dynamic_color = False; self.theme_cls.dynamic_color = True
            worst = (99, "")
            for style in ("Light", "Dark"):
                self.theme_cls.theme_style = style
                self.ui.apply(style, self.theme_cls)
                surface = list(self.theme_cls.surfaceColor)[:3]
                for tone in ("success", "warning", "error", "info", "neutral"):
                    fg = list(getattr(self.ui, tone))[:3]
                    for card in ("card", "card_raised", "header"):
                        r = contrast(fg, composite(list(getattr(self.ui, card)), surface))
                        if r < worst[0]: worst = (round(r, 2), f"{style}/{tone}/{card}")
            out[name] = {"primary_changed": list(self.theme_cls.primaryColor) != base_primary, "worst_contrast": worst[0], "where": worst[1]}
        out["on_colors_events"] = len(events)
        self.theme_cls.dynamic_color = False; self.theme_cls.theme_style = "Light"
        out["back_to_default"] = [round(c, 3) for c in self.theme_cls.primaryColor] == [round(c, 3) for c in base_primary]
        worst = min(v["worst_contrast"] for v in out.values() if isinstance(v, dict))
        ok = worst >= 4.5 and out["back_to_default"] and all(v["primary_changed"] for v in out.values() if isinstance(v, dict))
        out["ok"] = ok; out["min_contrast"] = worst
        print("RESULT " + json.dumps(out)); Clock.schedule_once(lambda dt: (self.stop(), os._exit(0 if ok else 1)), 0.1)
        return Widget()
A().run()
