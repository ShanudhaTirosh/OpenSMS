"""
Layout checker for the Kivy UI: runs the real app headless and, for each screen and width, reports
  * buttons shorter than 48 dp (touch target rule) and
  * widgets whose right edge is outside the window (clipping / horizontal overflow).

    cd app && xvfb-run -a python3 ../tools/ui_layout_check.py --widths 412 360 320 --screens SMS Mesh Settings
    add --shots DIR to save a screenshot per screen/width, --dark for the dark theme, --fail to exit 1 on any finding.

Desktop-only compat shim: the KivyMD commit pinned in requirements.txt rejects MDNavigationBar inside
MDNavigationLayout when run on desktop, so the shim lets it through (it does not touch app code).
"""
import argparse
import json
import os
import sys
import tempfile

ap = argparse.ArgumentParser()
ap.add_argument("--widths", type=int, nargs="+", default=[412, 360, 320])
ap.add_argument("--screens", nargs="+", default=["SMS", "Messages", "API", "System", "Mesh", "Settings"])
ap.add_argument("--shots")
ap.add_argument("--dark", action="store_true")
ap.add_argument("--fail", action="store_true")
ap.add_argument("--dialogs", nargs="*", default=[], help="also open and measure these dialogs (use ALL for every known one)")
ap.add_argument("--fontscale", type=float, default=1.0, help="simulate the Android system font scale (1.0 ... 2.0)")
ap.add_argument("--insets", help="simulate system bars/cutout overlap in px: left,top,right,bottom (e.g. 0,72,0,96)")
ap.add_argument("--seed", action="store_true", help="seed sample messages (incl. very long recipients and text) so list screens are populated")
ap.add_argument("--height", type=int, default=860)
ap.add_argument("--width", type=int, help=argparse.SUPPRESS)   # internal: one width per process (Kivy reads it at import)
args = ap.parse_args()

SCREEN_ID = {"SMS": "home_scr", "Messages": "messages_scr", "API": "api_scr", "System": "system_scr",
             "Mesh": "tailscale_scr", "Settings": "settings_scr", "Messages-filtered": "messages_scr", "Logs": "log_scr", "Drawer": "nav_drawer"}

if args.width is None:                       # parent: one child process per width, merge the findings
    import subprocess
    findings = []
    for w in args.widths:
        cmd = [sys.executable, __file__, "--width", str(w), "--screens", *args.screens, "--height", str(args.height)]
        cmd += (["--shots", args.shots] if args.shots else []) + (["--dark"] if args.dark else [])
        cmd += ["--seed"] if args.seed else []
        cmd += ["--fontscale", str(args.fontscale)]
        cmd += (["--insets", args.insets] if args.insets else [])
        cmd += (["--dialogs", *args.dialogs] if args.dialogs else [])
        out = subprocess.run(cmd, capture_output=True, text=True).stdout
        for line in out.splitlines():
            if line.startswith("RESULT "):
                findings += json.loads(line[7:])
    bad = [f for f in findings if f["small_buttons"] or f["overflow"]]
    for f in findings:
        flag = "ok " if not (f["small_buttons"] or f["overflow"]) else "BAD"
        print(f"{flag} {f['screen']:9} W={f['width']}: {len(f['small_buttons'])} small buttons, {len(f['overflow'])} overflowing")
        for b in f["small_buttons"]:
            print("      <48dp:", b)
        for o in f["overflow"]:
            print("      overflow:", o)
    sys.exit(1 if (bad and args.fail) else 0)

# ------------------------------------------------------------------ child: one width
home = tempfile.mkdtemp(prefix="opensms-layout-")
os.environ.update(KIVY_NO_ARGS="1", OPENSMS_ALLOW_SIMULATION="1", HOME=home, XDG_DATA_HOME=home)
if args.insets:
    os.environ["OPENSMS_FAKE_INSETS"] = args.insets
if args.fontscale != 1.0:
    os.environ["KIVY_METRICS_FONTSCALE"] = str(args.fontscale)   # what Kivy reads from Android Configuration.fontScale
sys.path.insert(0, os.getcwd())
from kivy.config import Config  # noqa: E402
Config.set("graphics", "width", str(args.width))
Config.set("graphics", "height", str(args.height))
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivymd.uix.navigationbar import MDNavigationBar  # noqa: E402
import kivymd.uix.navigationdrawer.navigationdrawer as nd  # noqa: E402
_orig = nd.MDNavigationLayout.add_widget
nd.MDNavigationLayout.add_widget = lambda self, w, index=0, canvas=None: (
    FloatLayout.add_widget(self, w, index, canvas) if isinstance(w, MDNavigationBar) else _orig(self, w, index, canvas))
import main as M  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.metrics import dp  # noqa: E402
from kivy.uix.scrollview import ScrollView  # noqa: E402
from kivymd.uix.button import MDButton, MDButtonText, MDIconButton  # noqa: E402
from kivymd.uix.navigationdrawer import MDNavigationDrawerItem  # noqa: E402

results = []
fake_insets = [int(x) for x in args.insets.split(',')] if args.insets else None


def _invisible_label(button):
    """A button whose label colour is (nearly) the colour behind it, e.g. a 'filled' chip whose label kept the outlined colour."""
    from kivymd.app import MDApp
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    def lum(rgb):
        return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])

    def contrast(a, b):
        hi, lo = max(lum(a), lum(b)), min(lum(a), lum(b))
        return (hi + 0.05) / (lo + 0.05)

    text = next((c for c in button.walk(restrict=True) if isinstance(c, MDButtonText)), None)
    if text is None or not text.text:
        return None
    fill = list(button.md_bg_color)
    bg = fill[:3] if fill[3] > 0.5 else list(MDApp.get_running_app().theme_cls.surfaceColor)[:3]
    ratio = contrast(list(text.color)[:3], bg)   # `color` is what is actually drawn (KV may set it directly)
    return f"label '{text.text[:20]}' unreadable on its button ({ratio:.1f}:1)" if ratio < 3.0 else None


def _clipped_text(widget):
    """A label whose rendered text is taller or wider than the label itself (text cut off or spilling over its neighbours)."""
    from kivy.uix.label import Label
    if not isinstance(widget, Label) or not widget.text or not widget.texture_size:
        return None
    tw, th = widget.texture_size
    if th > widget.height + dp(2) and widget.height > 0:
        return f"text '{widget.text[:22]}' is {round(th / dp(1))}dp tall in a {round(widget.height / dp(1))}dp box"
    if widget.shorten is False and tw > widget.width + dp(2) and widget.width > 0 and not getattr(widget, "text_size", [None, None])[0]:
        return f"text '{widget.text[:22]}' is {round(tw / dp(1))}dp wide in a {round(widget.width / dp(1))}dp box"
    return None


def _inside_scroll(widget):
    """True when the widget is content of a ScrollView (its position may be outside the viewport and is clipped there)."""
    from kivy.uix.scrollview import ScrollView
    p, seen = widget.parent, set()
    for _ in range(64):
        if p is None or id(p) in seen:
            return False
        seen.add(id(p))
        if isinstance(p, ScrollView):
            return True
        p = getattr(p, "parent", None)
    return False


def _inside_h_scroll(widget):
    """True when the widget lives in a horizontally scrollable container (it is meant to extend past the edge)."""
    from kivy.uix.scrollview import ScrollView
    p, seen = widget.parent, set()
    for _ in range(64):                      # bounded: the root's parent chain can end in a self-referencing Window
        if p is None or id(p) in seen:
            return False
        seen.add(id(p))
        if isinstance(p, ScrollView) and p.do_scroll_x:
            return True
        p = getattr(p, "parent", None)
    return False


def seed_messages(config_dir):
    import time
    from services.dbMgr import DatabaseManager
    db = DatabaseManager.get_instance(config_dir)
    now = time.time()
    rows = [("+94771234567", "Your verification code is 482913", "delivered", 300),
            ("ALPHANUMERIC-SENDER-ID-VERY-LONG", "Meeting moved to 3pm, see you in the lobby. Reply STOP to cancel and never ask again.", "sent", 3600),
            ("+94770001122", "x" * 140, "submitted", 60),
            ("+94775550101", "Hello from the gateway", "failed", 86400),
            ("+94779998877", "Queued message", "queued", 5)]
    for to, text, st, age in rows:
        mid = db.create_message(to, text, status="queued", provider="android")
        db.update_message_status(mid, st)
        with db._conn() as c:
            c.execute("UPDATE messages SET created_at=?, updated_at=? WHERE id=?", (now - age, now - age, mid))


DIALOGS = {
    "api-create": lambda app: app.root.ids.api_scr.show_create_dialog(),
    "api-revoke": lambda app: app.root.ids.api_scr._confirm_revoke("k1", "Home server"),
    "api-quick": lambda app: app.root.ids.api_scr.show_quick_connect_dialog(),
    "api-webhooks": lambda app: app.root.ids.api_scr.show_webhooks_dialog(),
    "msg-compose": lambda app: app.root.ids.messages_scr.show_compose_dialog(),
    "msg-detail": lambda app: app.root.ids.messages_scr.open_detail(
        {"id": "m1", "recipient": "+94771234567", "text": "Hello from the gateway", "status": "failed",
         "created_at": __import__("time").time() - 60, "carrier_error": "Radio is off (airplane mode?)", "parts": 1}),
    "sys-clear": lambda app: app.root.ids.system_scr._confirm_clear(30),
}


class Checker(M.OpenSmsApp):
    def on_start(self):
        super().on_start()
        if args.seed:
            seed_messages(self.config_dir)
        if args.dark:
            self.theme_style = "Dark"
        self.queue = list(args.screens)
        wanted = list(DIALOGS) if "ALL" in args.dialogs else args.dialogs
        self.queue += [f"dialog:{d}" for d in wanted]
        Clock.schedule_once(self.next, 2.5)

    def next(self, dt):
        if not self.queue:
            if os.environ.get("OPENSMS_DUMP_MODULES"):      # used by the build-size audit: which packages does a full run import?
                with open(os.environ["OPENSMS_DUMP_MODULES"], "w") as fh:
                    fh.write("\n".join(sorted(m for m in sys.modules if "." not in m)))
            print("RESULT " + json.dumps(results))
            self.stop()
            return
        name = self.queue.pop(0)
        if name.startswith("dialog:"):
            self.go_to_screen("SMS")
            try:
                DIALOGS[name[7:]](self)
            except Exception as e:           # a dialog that cannot open is itself a finding
                results.append({"screen": name, "width": args.width, "small_buttons": [], "overflow": [f"could not open: {e}"]})
                Clock.schedule_once(self.next, 0.2)
                return
            Clock.schedule_once(lambda d: self.measure(name), 1.2)
            return
        if name == "Drawer":
            self.go_to_screen("SMS")
            self.toggle_nav_drawer()
            Clock.schedule_once(lambda d: self.measure(name), 1.2)
            return
        self.go_to_screen("Messages" if name == "Messages-filtered" else name)
        if name == "Messages-filtered":
            self.root.ids.messages_scr.set_filter("failed")
        Clock.schedule_once(lambda d: self.measure(name), 1.5)

    def measure(self, name):
        is_dialog = name.startswith("dialog:")
        is_drawer = name == "Drawer"
        root = self.txt_dialog if is_dialog else (self.root.ids.nav_drawer if is_drawer else self.root.ids[SCREEN_ID[name]])
        if root is None:
            results.append({"screen": name, "width": args.width, "small_buttons": [], "overflow": ["dialog did not open"]})
            return self.next(0)
        small, over, invisible, clipped = [], [], [], []
        limit = root.to_window(root.right, 0)[0] if (is_dialog or is_drawer) else Window.width   # dialogs / drawer clip at their own edge
        for w in root.walk():
            if w.width <= 0 or w.height <= 0 or getattr(w, "opacity", 1) <= 0:
                continue
            if w.parent is not None and not w.get_root_window():
                continue
            if isinstance(w, MDButton) and w.height < dp(48) - 0.5:
                text = next((c.text for c in w.walk() if isinstance(c, MDButtonText)), "?")
                small.append(f"{text[:30]} ({round(w.height / dp(1))}dp)")
            if fake_insets and not is_dialog and not is_drawer and not _inside_scroll(w):   # scrolled content is judged by its scroll view
                l_, t_, r_, b_ = fake_insets
                wx, wy = w.to_window(w.x, w.y)
                if w.height > 0 and w.width > 0 and wx + w.width > 0 and wx < Window.width and (isinstance(w, (MDButton, MDIconButton, MDNavigationBar, ScrollView)) or hasattr(w, "text")):
                    if wy + w.height > Window.height - t_ + 1 and wy + w.height <= Window.height + 1 and w.height < dp(200):
                        over.append(f"{type(w).__name__} '{str(getattr(w, 'text', ''))[:20]}' sits under the status bar / cutout")
                    if wy < b_ - 1 and wy >= 0 and w.height < dp(200):
                        over.append(f"{type(w).__name__} '{str(getattr(w, 'text', ''))[:20]}' sits under the navigation bar")
                    if wx < l_ - 1 or wx + w.width > Window.width - r_ + 1:
                        over.append(f"{type(w).__name__} '{str(getattr(w, 'text', ''))[:20]}' sits under a side cutout")
            if isinstance(w, MDNavigationDrawerItem) and w.height < dp(48) - 0.5:
                small.append(f"drawer item ({round(w.height / dp(1))}dp)")
            if isinstance(w, MDIconButton) and (w.height < dp(48) - 0.5 or w.width < dp(48) - 0.5):
                small.append(f"icon button '{w.icon}' ({round(w.width / dp(1))}x{round(w.height / dp(1))}dp)")
            clipped_msg = _clipped_text(w)
            if clipped_msg:
                clipped.append(clipped_msg)
            if isinstance(w, MDButton):            # label check applies inside scroll views too (filter chips live there)
                bad = _invisible_label(w)
                if bad:
                    invisible.append(bad)
            if _inside_h_scroll(w):
                continue
            right = w.to_window(w.right, w.y)[0]
            if right > limit + 1 and w.to_window(w.x, w.y)[0] < limit:
                label = getattr(w, "text", "") or type(w).__name__
                over.append(f"{type(w).__name__} '{str(label)[:24]}' +{round((right - limit) / dp(1))}dp past the {'dialog' if is_dialog else 'screen'} edge")
        results.append({"screen": name, "width": args.width, "small_buttons": small, "overflow": over[:8] + invisible[:8] + clipped[:10]})
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            Window.screenshot(name=os.path.join(args.shots, f"{name.replace(':', '_')}_{args.width}.png"))
        if is_drawer:
            self.toggle_nav_drawer()
            Clock.schedule_once(self.next, 0.8)
        elif is_dialog:
            self.txt_dialog_closer()
            Clock.schedule_once(self.next, 0.8)
        else:
            self.next(0)


Checker().run()
