import os
os.environ['KIVY_GL_BACKEND'] = 'sdl2'
from kivy.config import Config
Config.set("graphics", "multisamples", "0")
import sys
import time
import json
import socket
import threading
from threading import Thread

from kivy.uix.widget import Widget
from kivy.core.clipboard import Clipboard
from kivy.lang import Builder
from kivy.core.window import Window
from kivy.utils import platform
from kivy.metrics import dp, sp
from kivy.clock import Clock
from kivy.properties import StringProperty, NumericProperty, ObjectProperty, BooleanProperty, ColorProperty

# debug
try:
    from kivy.graphics.opengl import glGetString, GL_VENDOR, GL_RENDERER, GL_VERSION
    print("GL_VENDOR:", glGetString(GL_VENDOR))
    print("GL_RENDERER:", glGetString(GL_RENDERER))
    print("GL_VERSION:", glGetString(GL_VERSION))
except Exception as e:
    print(f"OpenGL info query skipped: {e}")

from kivymd.uix.widget import MDWidget
from kivymd.app import MDApp
from kivymd.uix.navigationbar import MDNavigationBar, MDNavigationItem
from kivymd.uix.screen import MDScreen
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDButton, MDButtonIcon, MDButtonText
from kivymd.uix.textfield import MDTextField
from kivymd.uix.dialog import MDDialog, MDDialogHeadlineText, MDDialogSupportingText, MDDialogButtonContainer, MDDialogContentContainer

# import screens (else pyinstaller may ignore it)
import ui.kv  # noqa: F401  (KV globals: SP_*, R_*, TOUCH) must exist before the screens build their rules
from screens.mainScr import ButtonControl, AppHomeBox
from screens.settings import SettingsBox, ApiKeyTxtbox
from screens.tailscaleScr import TailscaleBox
from services.smsApi import send_sms, calculate_sms_segments, sanitize_phone_number, get_active_sims
from services.dbMgr import DatabaseManager
from services.updateMgr import UpdateManager, install_gate

# import services
from services.postApi import get_api_keys, set_config_path, generate_new_api_key
from services.pathMgr import atomic_write_json, get_device_ip_addresses, get_network_interfaces_info
from services.tailscaleSvc import TailscaleService, BIND_ALL, BIND_MODES, normalize_bind_mode
from services.lifecycle import initial_request, resp_is_fresh
from services import dynamicColor as dynamic_color
from services.asyncRefresh import Coalescer
from ui.bridge import UiTokens
from ui.motion import Motion
from ui.insets import WindowInsets
from services import insets as insets_svc
from services import backNav as back_nav
from services import systemBars
from ui.predictive_back import PredictiveBack
from services import motion as motion_policy
from ui.dialogs import stacked_actions
from services.netSnapshot import build_snapshot
from services import tsEmbed

# IMPORTANT: Set this property for keyboard behavior
Window.softinput_mode = "below_target"

# import platform specific modules
if platform == "android":
    from jnius import autoclass, cast
    from android.permissions import check_permission, request_permissions, Permission
    from screens.kivymd_patch import disable_gpu_ripple, disable_hover
    from services.android_env import on_android
    disable_gpu_ripple()
    if on_android():
        disable_hover()
else:
    from services.appSvc import app_service_thread
    from services.pathMgr import get_user_data_dir

# Allow MDNavigationBar inside MDNavigationLayout on all platforms (including Android)
try:
    from kivy.uix.floatlayout import FloatLayout
    import kivymd.uix.navigationdrawer.navigationdrawer as nd
    _orig_nav_add = nd.MDNavigationLayout.add_widget
    nd.MDNavigationLayout.add_widget = lambda self, w, index=0, canvas=None: (
        FloatLayout.add_widget(self, w, index, canvas)
        if isinstance(w, MDNavigationBar)
        else _orig_nav_add(self, w, index, canvas)
    )
except Exception:
    pass

# Local classes
class BaseMDNavigationItem(MDNavigationItem):
    icon = StringProperty()
    text = StringProperty()

class MainScreenBox(MDBoxLayout):
    """Root container: padded by `app.insets` (see ui/insets.py) so nothing is drawn under the system bars."""


## Global definitions
from app_version import __version__  # single source: app/app_version.py


# Determine the base path for your application's resources
if getattr(sys, 'frozen', False):
    # Running as a PyInstaller bundle
    base_path = sys._MEIPASS
else:
    # Running in a normal Python environment
    base_path = os.path.dirname(os.path.abspath(__file__))
kv_file_path = os.path.join(base_path, 'main_layout.kv')

## Main App Class
class OpenSmsApp(MDApp):
    theme_style = StringProperty("Light")
    insets = ObjectProperty(None)   # system-bar / cutout overlap in px for KV padding (ui/insets.py)
    motion = ObjectProperty(None)   # reduced-effects state and shared animations (ui/motion.py)
    ui = ObjectProperty(None)   # design tokens for KV: app.ui.card, app.ui.success ... (ui/tokens.py)
    screen_title = StringProperty("OpenSMS • Gateway")
    app_version = StringProperty(__version__)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ui = UiTokens("Light")
        self.motion = Motion()
        self.insets = WindowInsets(fallback=self._legacy_insets)
        self.predictive_back = PredictiveBack(self.back_would_navigate, self.perform_back)
        self.theme_cls.on_colors = self._on_scheme_changed   # KivyMD calls this after it (re)builds its colour scheme
        Window.bind(on_keyboard=self.events)
        self.txt_dialog = None
        self.test_dialog = None
        self._stop_service_when_stopped = False
        self.api_started = False
        self.key_exists = False
        self.api_key = None
        self.detected_ips = ["127.0.0.1"]
        self.is_settings_refreshing = False
        self.latest_update_info = None
        self.last_seen_activity = 0.0
        self._net_refresh = Coalescer(self._net_refresh_job)
        self._metrics_refresh = Coalescer(self._metrics_refresh_job)
        self.config_template = {
            "app": "opensms",
            "port": 9292,
            "boot": False,
            "wakelock": True,
            "theme": "Light",
            "dynamic_color": False,
            "motion": motion_policy.PREF_AUTO,
            "auto_update": True,
            "sim_slot": -1,
            "bind_mode": BIND_ALL,
            "server_desired": "stop",
            "ts_embedded": "down",
            "ts_forget_id": 0,
            "tailscale": {}
        }
        self.req_template = {
            "port": 9292,
            "server": "stop",
            "bind": BIND_ALL,
        }

    def build(self):
        self.theme_cls.primary_palette = "Blue"
        self.theme_cls.accent_palette = "Orange"
        theme = self.config_template.get("theme", "Light")
        self.theme_style = theme
        self.theme_cls.theme_style = theme
        return Builder.load_file(kv_file_path)

    def on_theme_style(self, instance, value):
        systemBars.apply_icon_appearance(value)
        if self.ui is not None:
            self.ui.apply(value, self.theme_cls if self.theme_cls.dynamic_color else None)
        if self.theme_cls.theme_style != value:
            self.theme_cls.theme_style = value

    ## App logics
    def on_start(self):
        # for android
        if platform == "android":
            from android.storage import app_storage_path
            sdk_version = 28
            try:
                VERSION = autoclass('android.os.Build$VERSION')
                sdk_version = VERSION.SDK_INT
                print(f"Android SDK version: {sdk_version}")
            except Exception as e:
                print(f"Could not check android SDK version: {e}")

            # Guard permission requests for older android versions (API < 33 has no POST_NOTIFICATIONS)
            # READ_PHONE_STATE is needed to list SIM cards and to route a message by SIM slot
            self.android_permissions = [Permission.WAKE_LOCK, Permission.SEND_SMS, Permission.READ_PHONE_STATE]
            if sdk_version >= 33:
                try:
                    self.android_permissions.append(Permission.POST_NOTIFICATIONS)
                except Exception as ex:
                    print(f"POST_NOTIFICATIONS permission not available: {ex}")

            request_permissions(self.android_permissions, self.permission_callback)
            self.internal_storage = app_storage_path()
            self.config_dir = os.path.join(self.internal_storage, 'config')
            os.makedirs(self.config_dir, exist_ok=True)
            self.request_path = os.path.join(self.config_dir, "request.json")
            self.resp_path = os.path.join(self.config_dir, "resp.json")
            # NOTE: resp.json is kept (a running service keeps writing it) and the request file is written once
            # the saved settings are loaded, so reopening the app never changes the gateway's state.
            # start the listener service on Android (a no-op if it is already running)
            try:
                self.start_service()
            except Exception as e:
                print(f"Error while starting android service: {e}")
        # non android platforms
        else:
            self.internal_storage = get_user_data_dir(self.config_template["app"])
            self.config_dir = os.path.join(str(self.internal_storage), 'config')
            os.makedirs(self.config_dir, exist_ok=True)
            self.request_path = os.path.join(self.config_dir, "request.json")
            self.resp_path = os.path.join(self.config_dir, "resp.json")
            Thread(target=app_service_thread, daemon=True).start()

        # All generic setups
        set_config_path(self.config_dir, register_receipts=False)   # the service process owns SMS receipts
        self.app_config = os.path.join(self.config_dir, "config.json")
        auto_start_sw = self.root.ids.settings_scr.ids.auto_start_sw
        port_no_inp = self.root.ids.settings_scr.ids.port_no_inp
        wakelock_sw = self.root.ids.settings_scr.ids.wakelock_sw
        dark_theme_sw = self.root.ids.settings_scr.ids.dark_theme_sw

        scrub_ts_key = False
        if os.path.exists(self.app_config):
            try:
                with open(self.app_config, "r", encoding="utf-8") as cf:
                    saved_config = json.load(cf)
                self.config_template["port"] = int(saved_config.get("port", 9292))
                self.config_template["boot"] = bool(saved_config.get("boot", False))
                self.config_template["wakelock"] = bool(saved_config.get("wakelock", True))
                self.config_template["theme"] = saved_config.get("theme", "Light")
                self.config_template["dynamic_color"] = bool(saved_config.get("dynamic_color", False))
                self.config_template["motion"] = motion_policy.normalize_pref(saved_config.get("motion"))
                self.config_template["auto_update"] = bool(saved_config.get("auto_update", True))
                self.config_template["sim_slot"] = int(saved_config.get("sim_slot", -1))
                if "tailscale" in saved_config and isinstance(saved_config["tailscale"], dict):
                    if saved_config["tailscale"]:
                        # SEC-04 / TS-01: older versions stored a Tailscale credential and a typed-in
                        # "connection". Both are dropped; Tailscale state is now only ever observed.
                        scrub_ts_key = True
                    self.config_template["tailscale"] = {}
                if saved_config.get("bind_mode") in BIND_MODES:
                    self.config_template["bind_mode"] = saved_config["bind_mode"]
                self.config_template["server_desired"] = "start" if saved_config.get("server_desired") == "start" else "stop"
                self.config_template["ts_embedded"] = "up" if saved_config.get("ts_embedded") == "up" else "down"
                self.config_template["ts_forget_id"] = int(saved_config.get("ts_forget_id", 0) or 0)
            except Exception as e:
                print(f"Config load error: {e}")

            if scrub_ts_key:
                self.write_app_conf()
            self.req_template["port"] = int(self.config_template["port"])
            self.req_template["bind"] = normalize_bind_mode(self.config_template.get("bind_mode"))
        else:
            self.write_app_conf()
        # Restore the user's last choice (running / stopped) instead of forcing "stop" at every launch
        self.req_template.update(initial_request(
            self.config_template, self.req_template.get("port", 9292), self.req_template.get("bind", BIND_ALL)))
        self.write_request()

        self.theme_style = self.config_template.get("theme", "Light")
        self.theme_cls.theme_style = self.theme_style
        self.apply_dynamic_color()
        self.apply_motion()
        self.insets.refresh_soon(0.2)
        self.predictive_back.start()   # inert unless the build opted in to android:enableOnBackInvokedCallback
        systemBars.apply_icon_appearance(self.theme_style)
        Clock.schedule_once(lambda dt: self.insets.refresh(), 2.0)   # decor view insets arrive after the first frames
        self.refresh_settings_view()

        # Initialize Tailscale service with saved config
        TailscaleService.init_config(self.config_template)

        api_keys = get_api_keys()
        if len(api_keys) >= 1:
            self.key_exists = True

        # Discover network IP addresses and refresh live metrics
        self.update_network_addresses()
        self.update_home_metrics()

        # Periodically refresh network status & Tailscale state
        Clock.schedule_interval(lambda dt: self.update_network_addresses(), 10.0)

        # Check for updates automatically in background if enabled
        if self.config_template.get("auto_update", True):
            Clock.schedule_once(lambda dt: Thread(target=self.check_for_updates_background, daemon=True).start(), 2.0)

        Thread(target=self.resp_check_loop, daemon=True).start()
        print("Init success...")

    def on_resume(self):
        """Called when returning from background or switching back from another app."""
        self.apply_motion()   # the system animation setting may have changed while we were away
        self.insets.refresh_soon(0.2)
        self.update_network_addresses()
        self.update_home_metrics()
        if hasattr(self, "root") and self.root:
            try:
                if "messages_scr" in self.root.ids:
                    self.root.ids.messages_scr.reload(quiet=True)
            except Exception as e:
                print(f"Notice on_resume refresh: {e}")

    def update_network_addresses(self):
        """Refresh the address/Tailscale labels. The scan runs on a worker thread (never on the UI thread); a request
        that arrives while a scan is running triggers one more run with the newest port / bind mode."""
        self._net_refresh.request()

    def _net_refresh_job(self):
        port = self.req_template.get("port", 9292)
        bind_mode = self.config_template.get("bind_mode", BIND_ALL)
        snap = build_snapshot(port, bind_mode, self.ts_embedded_status())
        Clock.schedule_once(lambda dt: self._apply_network_snapshot(snap, port), 0)

    def _apply_network_snapshot(self, snap, port):
        self.detected_ips = snap["detected_ips"]
        try:
            home_scr = self.root.ids.home_scr
            home_scr.is_online = self.api_started
            home_scr.has_tailscale = snap["is_ts_connected"]

            if "ts_chip_lbl" in home_scr.ids:
                if snap["is_ts_connected"] and snap["active_ts_ip"]:
                    source_label = "Built-in" if snap["emb_connected"] and not snap["mesh_connected"] else "Mesh"
                    home_scr.ids.ts_chip_lbl.text = f"Tailscale {source_label}: Connected ({snap['active_ts_ip']})"
                elif snap["is_ts_connected"]:
                    home_scr.ids.ts_chip_lbl.text = "Tailscale Mesh: Connected"
                else:
                    home_scr.ids.ts_chip_lbl.text = "Tailscale: Not connected (Tap to connect)"

            if "ip_addresses_lbl" in home_scr.ids:
                home_scr.ids.ip_addresses_lbl.text = ", ".join(snap["all_ips"])

            if "api_endpoint_lbl" in home_scr.ids:
                home_scr.ids.api_endpoint_lbl.text = f"Endpoint ({snap['net_type']}): {snap['endpoint']}"

            if "tailscale_scr" in self.root.ids:
                self.root.ids.tailscale_scr.update_tailscale_info(port=port)
        except Exception as e:
            print(f"Notice: address labels not ready: {e}")

    def get_service_class(self, activity):
        try:
            pkg = activity.getPackageName()
            return autoclass(f"{pkg}.ServiceOpensmssvc")
        except Exception:
            try:
                return autoclass('com.shanutechx.opensms.ServiceOpensmssvc')
            except Exception:
                return autoclass('in.daslearning.opensms.ServiceOpensmssvc')

    def start_service(self):
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        mActivity = PythonActivity.mActivity
        service = self.get_service_class(mActivity)
        argument = os.environ.get('PYTHON_SERVICE_ARGUMENT', '')
        print(f"PYTHON_SERVICE_ARGUMENT: {argument}")
        service.start(mActivity, 'icon', 'OpenSMS API', 'Service Running', argument)

    def stop_service(self):
        PythonActivity = autoclass('org.kivy.android.PythonActivity')
        mActivity = PythonActivity.mActivity
        service = self.get_service_class(mActivity)
        service.stop(mActivity)


    def resp_check_loop(self):
        import time
        time.sleep(0.5)
        while True:
            resp = None
            if os.path.exists(self.resp_path):
                try:
                    with open(self.resp_path, "r", encoding="utf-8") as rf:
                        resp = json.load(rf)
                    if resp and not resp_is_fresh(resp):
                        resp = None   # stale status from a service that is no longer running
                    if resp:
                        server_stat = resp.get("server", "")
                        port = self.req_template.get("port", 9292)

                        if server_stat == "started" and not self.api_started:
                            self.api_started = True
                            # needed only for this transition; reuse a scan from the last 10 s instead of rescanning
                            preferred_endpoint, net_type = TailscaleService.get_preferred_endpoint(
                                port, self.config_template.get('bind_mode', BIND_ALL), max_age=10.0)
                            # Thread-safe UI update
                            def update_started_ui(dt):
                                home = self.root.ids.home_scr
                                home.is_online = True
                                home.ids.api_srv_lbl.text = "GATEWAY ONLINE"
                                home.ids.api_port_sublbl.text = f"Listening on Port {port} • Ready"
                                home.ids.api_srv_btn.btn_icon = "stop"
                                home.ids.api_srv_btn.btn_txt = "Stop Server"
                                home.ids.api_srv_btn.btn_colour = list(self.ui.stop)
                                if "status_icon" in home.ids:
                                    home.ids.status_icon.icon = "check-circle"
                                if "api_endpoint_lbl" in home.ids:
                                    home.ids.api_endpoint_lbl.text = f"Endpoint ({net_type}): {preferred_endpoint}"
                                self.show_toast_msg("API Server Started")
                            Clock.schedule_once(update_started_ui)

                        elif server_stat == "stopped" and self.api_started:
                            self.api_started = False
                            if self._stop_service_when_stopped:
                                # The user pressed Stop: end the background service too (and its notification)
                                self._stop_service_when_stopped = False
                                Clock.schedule_once(lambda dt: self.stop_service(), 0.5)
                            # Thread-safe UI update
                            def update_stopped_ui(dt):
                                home = self.root.ids.home_scr
                                home.is_online = False
                                home.ids.api_srv_lbl.text = "GATEWAY STANDBY"
                                home.ids.api_port_sublbl.text = f"Port {port} • Tap Start Server below"
                                home.ids.api_srv_btn.btn_icon = "play"
                                home.ids.api_srv_btn.btn_txt = "Start Server"
                                home.ids.api_srv_btn.btn_colour = list(self.ui.go)
                                if "status_icon" in home.ids:
                                    home.ids.status_icon.icon = "cellphone-wireless"
                                self.show_toast_msg("API Server Stopped")
                            Clock.schedule_once(update_stopped_ui)

                        elif server_stat == "error":
                            error_detail = resp.get("error", "Port conflict or bind error")
                            if self.api_started:
                                self.api_started = False
                            def update_error_ui(dt):
                                home = self.root.ids.home_scr
                                home.is_online = False
                                home.ids.api_srv_lbl.text = "SERVER ERROR"
                                home.ids.api_port_sublbl.text = f"Error: {error_detail}"
                                home.ids.api_srv_btn.btn_icon = "play"
                                home.ids.api_srv_btn.btn_txt = "Start Server"
                                home.ids.api_srv_btn.btn_colour = list(self.ui.go)
                                self.show_toast_msg(f"Server Error: {error_detail}", is_error=True)
                            Clock.schedule_once(update_error_ui)

                        # Synchronize live metrics when activity occurs
                        last_act = resp.get("last_activity", 0.0)
                        if last_act and last_act > self.last_seen_activity:
                            self.last_seen_activity = last_act
                            Clock.schedule_once(lambda dt: self.update_home_metrics())

                except Exception as e:
                    # Ignore transient read collisions while file is being written
                    pass
            time.sleep(1.5)

    def write_app_conf(self):
        atomic_write_json(self.app_config, self.config_template)

    def open_battery_settings(self, instance=None):
        """Open Android's battery-optimisation list so the user can exempt OpenSMS (keeps the gateway alive in Doze)."""
        if platform != "android":
            self.show_toast_msg("Only available on Android")
            return
        try:
            Intent = autoclass('android.content.Intent')
            Settings = autoclass('android.provider.Settings')
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            intent = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
            PythonActivity.mActivity.startActivity(intent)
        except Exception as e:
            self.show_toast_msg(f"Could not open battery settings: {e}", is_error=True)

    # ---- built-in Tailscale (experimental; the engine lives in the background service)
    def ts_embedded_status(self) -> dict:
        """The engine's status as last published by the service ({} when the service is not running)."""
        try:
            with open(self.resp_path, "r", encoding="utf-8") as rf:
                resp = json.load(rf)
        except (OSError, ValueError, AttributeError):
            return {}
        return (resp.get("ts_embedded") or {}) if resp_is_fresh(resp) else {}

    def _ts_set_desired(self, value: str):
        self.config_template["ts_embedded"] = value
        self.req_template["ts_embedded"] = value
        self.req_template["ts_forget_id"] = self.config_template.get("ts_forget_id", 0)
        Thread(target=self.write_app_conf, daemon=True).start()
        self.write_request()

    def ts_embedded_connect(self, key_text: str, hostname: str = "", control_url: str = "") -> bool:
        """Hand a key to the service through a private one-shot file and ask it to connect. Returns True if sent."""
        if not self.service_alive():
            if platform == "android":
                try:
                    self.start_service()
                except Exception as e:
                    print(f"Error while starting android service: {e}")
            else:
                if not getattr(self, "_service_thread_started", False):
                    from services.appSvc import app_service_thread
                    Thread(target=app_service_thread, daemon=True).start()
                    self._service_thread_started = True
        status = self.ts_embedded_status()
        if status.get("available") is False:
            self.show_toast_msg("This build does not include the built-in Tailscale engine.", is_error=True)
            return False
        if not (key_text or "").strip() and status.get("saved_identity"):
            self._ts_set_desired("up")               # no key typed: resume with the saved device identity
            self.show_toast_msg("Reconnecting...")
            return True
        try:
            kind, value = tsEmbed.classify_key(key_text)
            ctrl = tsEmbed.validate_control_url(control_url)
            tsEmbed.write_secret(self.config_dir, kind, value, hostname.strip(), ctrl or "")
        except tsEmbed.KeyProblem as e:
            self.show_toast_msg(str(e), is_error=True)
            return False
        except OSError as e:
            self.show_toast_msg(f"Could not hand the key to the service: {e}", is_error=True)
            return False
        self._ts_set_desired("up")
        self.show_toast_msg("Connecting to your tailnet...")
        return True

    def ts_embedded_disconnect(self, instance=None):
        self._ts_set_desired("down")
        self.show_toast_msg("Built-in Tailscale disconnected (the device identity is kept)")

    def ts_embedded_forget(self, instance=None):
        def do_forget(*_):
            self.txt_dialog_closer()
            self.config_template["ts_forget_id"] = int(self.config_template.get("ts_forget_id", 0)) + 1
            self._ts_set_desired("down")
            self.show_toast_msg("Device forgotten. Remove it from the Tailscale admin console too.")
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(MDButtonText(text="Cancel"), style="text", on_release=self.txt_dialog_closer),
            MDButton(MDButtonText(text="Forget", theme_text_color="Custom", text_color=self.ui.error), style="text", on_release=do_forget),
            spacing="8dp",
        )
        self.show_text_dialog(
            "Forget this device?",
            "The built-in node disconnects and deletes its identity from this phone. You will need a new key to connect again. "
            "The device entry stays in your Tailscale admin console until you remove it there.",
            None, buttons)

    def service_alive(self) -> bool:
        """True when the background service has written a recent heartbeat."""
        try:
            with open(self.resp_path, "r", encoding="utf-8") as rf:
                return resp_is_fresh(json.load(rf))
        except (OSError, ValueError):
            return False

    def require_gateway_service(self) -> bool:
        """In-app sending needs the service (it owns the queue). Explain instead of queueing into the void."""
        if self.service_alive():
            return True
        self.show_toast_msg("The gateway is not running. Open Home and tap Start Server first.", is_error=True)
        return False

    def write_request(self):
        atomic_write_json(self.request_path, self.req_template)

    def api_server_mgr(self, instance=None):
        permissions_ok = self.check_request_android_permission()
        if not permissions_ok:
            return
        key_ok = self.check_if_key_exists()
        if key_ok:
            if not self.api_started:
                self.config_template["server_desired"] = "start"
                Thread(target=self.write_app_conf, daemon=True).start()
                self._stop_service_when_stopped = False
                if platform == "android":
                    try:
                        self.start_service()      # idempotent: "service exists, do not start again"
                    except Exception as e:
                        print(f"Error while starting android service: {e}")
                self.req_template["server"] = "start"
                self.write_request()
            else:
                self.config_template["server_desired"] = "stop"
                Thread(target=self.write_app_conf, daemon=True).start()
                self._stop_service_when_stopped = platform == "android"
                self.req_template["server"] = "stop"
                self.write_request()
        else:
            self.new_api_key_pop()

    def check_request_android_permission(self):
        if platform == "android":
            permission_flag = True
            for permission in self.android_permissions:
                tmp_flag = check_permission(permission)
                if not tmp_flag:
                    permission_flag = False
                    break
            if not permission_flag:
                request_permissions(self.android_permissions, self.permission_callback)
            return permission_flag
        else:
            return True

    def permission_callback(self, permissions, results):
        if False in results:
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            current_activity = PythonActivity.mActivity
            usr_deny_flag = False
            for permission in permissions:
                try:
                    should_show = current_activity.shouldShowRequestPermissionRationale(permission)
                    if not should_show:
                        usr_deny_flag = True
                        break
                except Exception:
                    pass
            if usr_deny_flag:
                print("Permission permanently denied by user")
                Clock.schedule_once(lambda dt: self.show_settings_popup())

    def show_settings_popup(self):
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Cancel"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            MDButton(
                MDButtonText(text="Open Settings", theme_text_color="Custom", text_color=self.ui.warning),
                style="text",
                on_release=self.open_android_settings
            ),
            spacing="8dp",
        )
        self.show_text_dialog(
            "Permissions Missing",
            "Please grant SMS and Notification permissions in Android Settings for OpenSMS to work properly.",
            None,
            buttons
        )

    def open_android_settings(self, instance=None):
        self.txt_dialog_closer()
        try:
            Intent = autoclass('android.content.Intent')
            Settings = autoclass('android.provider.Settings')
            Uri = autoclass('android.net.Uri')
            PythonActivity = autoclass('org.kivy.android.PythonActivity')
            activity = PythonActivity.mActivity
            intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
            uri = Uri.fromParts("package", activity.getPackageName(), None)
            intent.setData(uri)
            activity.startActivity(intent)
        except Exception as e:
            print(f"Error opening settings: {e}")

    def check_if_key_exists(self):
        api_keys = get_api_keys()
        self.key_exists = (len(api_keys) >= 1)
        return self.key_exists

    def new_api_key_pop(self):
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Cancel"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            MDButton(
                MDButtonText(text="Generate", theme_text_color="Custom", text_color=self.ui.success),
                style="text",
                on_release=self.create_new_api_key
            ),
            spacing="8dp",
        )
        self.show_text_dialog(
            "Generate API Key",
            "Generate a new API key? Existing keys keep working until they are revoked.",
            None,
            buttons
        )

    def create_new_api_key(self, instance=None):
        self.txt_dialog_closer()
        self.api_key = generate_new_api_key()
        if self.api_key:
            # SEC-06: the secret is NOT auto-copied to the clipboard and NOT injected into the
            # code-snippet cache; the user copies it explicitly from the dialog below.
            if "tailscale_scr" in self.root.ids:
                port = self.req_template.get("port", 9292)
                self.root.ids.tailscale_scr.update_tailscale_info(port=port)
            custom = MDDialogContentContainer(
                ApiKeyTxtbox(text=self.api_key)
            )
            buttons = MDDialogButtonContainer(
                Widget(),
                MDButton(
                    MDButtonText(text="Dismiss"),
                    style="text",
                    on_release=self.close_key_dialog
                ),
                MDButton(
                    MDButtonText(text="Copy Key", theme_text_color="Custom", text_color=self.ui.success),
                    style="text",
                    on_release=self.copy_api_key
                ),
                spacing="8dp",
            )
            self.show_text_dialog(
                "Your New API Key",
                "Tap Copy Key and store it securely. It will not be shown again.",
                custom,
                buttons
            )
        else:
            Clock.schedule_once(lambda dt: self.show_toast_msg("Failed to generate API key, try again!", is_error=True))

    def copy_api_key(self, instance=None):
        if self.api_key:
            Clipboard.copy(self.api_key)
        self.close_key_dialog()
        Clock.schedule_once(lambda dt: self.show_toast_msg("API Key copied to clipboard."))

    def close_key_dialog(self, instance=None):
        self.txt_dialog_closer()
        # SEC-01: Wipe API key from memory after copy/dismiss
        self.api_key = None

    ## Copy helpers for home screen
    def _get_active_endpoint(self) -> tuple[str, str]:
        port = self.req_template.get("port", 9292)
        mode = self.config_template.get('bind_mode', BIND_ALL)
        ts_status = TailscaleService.get_status(max_age=None)   # UI thread: use the last scan, never block on a new one
        emb_status = self.ts_embedded_status()
        emb_connected = emb_status.get("state") == "connected"
        emb_ip = emb_status.get("ip") or (emb_status.get("addresses") or [None])[0]

        preferred_endpoint, net_type = TailscaleService.get_preferred_endpoint(port, mode, max_age=None)
        if emb_connected and emb_ip and not ts_status.get("connected"):
            net_type = "Tailscale (embedded)"
            preferred_endpoint = f"http://{emb_ip}:{port}/sms/"
        return preferred_endpoint, net_type

    def copy_endpoint_url(self, instance=None):
        endpoint, _ = self._get_active_endpoint()
        Clipboard.copy(endpoint)
        self.show_toast_msg(f"Copied endpoint: {endpoint}")

    def copy_curl_example(self, instance=None):
        endpoint, _ = self._get_active_endpoint()
        curl_cmd = (
            f"curl -i -X POST '{endpoint}' \\\n"
            f"  -H 'Content-Type: application/json' \\\n"
            f"  -H 'Authorization: Bearer YOUR_API_KEY' \\\n"
            f"  -d '{{\"number\": \"+1234567890\", \"text\": \"Hello from OpenSMS!\"}}'"
        )
        Clipboard.copy(curl_cmd)
        self.show_toast_msg("cURL command copied to clipboard!")

    ## Settings section
    def save_settings(self, instance=None, control_txt="none"):
        port_no_inp = self.root.ids.settings_scr.ids.port_no_inp
        auto_start_sw = self.root.ids.settings_scr.ids.auto_start_sw
        self.config_template["boot"] = auto_start_sw.active

        raw_port = port_no_inp.text.strip()
        if raw_port:
            try:
                port_no = int(raw_port)
                if not (1025 <= port_no <= 65535):
                    self.show_toast_msg("Port must be between 1025 and 65535", is_error=True)
                    return
                self.config_template["port"] = port_no
                self.req_template["port"] = port_no
            except ValueError:
                self.show_toast_msg("Invalid port number", is_error=True)
                return

        port = self.config_template["port"]
        boot = self.config_template["boot"]
        print(f"Service configuration saved: boot={boot}, port={port}")
        Thread(target=self.write_app_conf, daemon=True).start()
        Thread(target=self.write_request, daemon=True).start()
        self.update_network_addresses()
        Clock.schedule_once(lambda dt: self.show_toast_msg("Settings saved successfully."))

    def toggle_theme(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        new_style = "Dark" if is_active else "Light"
        if self.theme_style == new_style and self.theme_cls.theme_style == new_style:
            return
        self.theme_style = new_style
        self.theme_cls.theme_style = new_style
        self.config_template["theme"] = new_style
        Thread(target=self.write_app_conf, daemon=True).start()

    def _legacy_insets(self):
        """Used only when the real overlap cannot be measured: the old assumption of a status bar over the top edge."""
        if platform != "android":
            return insets_svc.ZERO
        try:
            from android.display_cutout import get_height_of_bar
            return insets_svc.Insets(top=int(get_height_of_bar("status")))
        except Exception:
            return insets_svc.Insets(top=int(dp(28)))

    def apply_motion(self):
        """Decide whether effects are reduced (device, system setting, user choice) and set the screen transition."""
        self.motion.refresh(self.config_template.get("motion", motion_policy.PREF_AUTO))
        try:
            self.root.ids.screen_manager.transition = self.motion.make_transition()
        except Exception as e:
            print(f"Notice: screen transition not updated: {e}")

    def toggle_reduce_motion(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        pref = motion_policy.PREF_ON if is_active else motion_policy.PREF_AUTO
        if self.config_template.get("motion") == pref:
            return
        self.config_template["motion"] = pref
        self.apply_motion()
        Thread(target=self.write_app_conf, daemon=True).start()

    def _on_scheme_changed(self):
        """The M3 scheme changed (theme switch or wallpaper colours on/off): refresh the tokens that depend on it."""
        if self.ui is not None:
            self.ui.apply(self.theme_style, self.theme_cls if self.theme_cls.dynamic_color else None)

    def apply_dynamic_color(self):
        """Turn wallpaper colours on or off. Only Android 12+ honours it; everywhere else (and on any error) the
        regular Blue palette stays in charge."""
        want = bool(self.config_template.get("dynamic_color")) and dynamic_color.is_supported()
        try:
            if self.theme_cls.dynamic_color != want:
                self.theme_cls.dynamic_color = want
        except Exception as e:
            print(f"Notice: dynamic colour unavailable, using the default palette: {e}")
            want = False
            try:
                self.theme_cls.dynamic_color = False
            except Exception:
                pass
        self.ui.apply(self.theme_style, self.theme_cls if want else None)

    def toggle_dynamic_color(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        if bool(self.config_template.get("dynamic_color")) == bool(is_active):
            return
        self.config_template["dynamic_color"] = bool(is_active)
        self.apply_dynamic_color()
        Thread(target=self.write_app_conf, daemon=True).start()

    def toggle_wakelock_setting(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        if self.config_template.get("wakelock") == is_active:
            return
        self.config_template["wakelock"] = is_active
        # The wake lock is held by the background service while the server runs; tell it the new setting
        self.req_template["wakelock"] = bool(is_active)
        Thread(target=self.write_request, daemon=True).start()
        Thread(target=self.write_app_conf, daemon=True).start()

    def toggle_auto_start(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        if self.config_template.get("boot") == is_active:
            return
        self.config_template["boot"] = is_active
        Thread(target=self.write_app_conf, daemon=True).start()

    def toggle_auto_update(self, switch_instance, is_active=None):
        if self.is_settings_refreshing:
            return
        if is_active is None:
            is_active = switch_instance.active
        if self.config_template.get("auto_update") == is_active:
            return
        self.config_template["auto_update"] = is_active
        Thread(target=self.write_app_conf, daemon=True).start()

    def cycle_sim_slot(self, instance=None):
        current = self.config_template.get("sim_slot", -1)
        next_slot = 0 if current == -1 else (1 if current == 0 else -1)
        self.config_template["sim_slot"] = next_slot
        self.update_sim_slot_ui()
        Thread(target=self.write_app_conf, daemon=True).start()
        label = "Auto" if next_slot == -1 else f"SIM {next_slot + 1}"
        self.show_toast_msg(f"Preferred SIM set to {label}")

    def update_sim_slot_ui(self):
        try:
            slot = self.config_template.get("sim_slot", -1)
            txt = "Auto" if slot == -1 else f"SIM {slot + 1}"
            supporting = "Auto-detect (System default)" if slot == -1 else f"Carrier Slot {slot + 1}"
            if hasattr(self.root, 'ids') and 'settings_scr' in self.root.ids:
                scr = self.root.ids.settings_scr.ids
                if "sim_cycle_btn_txt" in scr:
                    scr.sim_cycle_btn_txt.text = txt
                if "sim_slot_supporting_txt" in scr:
                    scr.sim_slot_supporting_txt.text = supporting
        except Exception as e:
            print(f"Notice: sim slot ui update error: {e}")

    def update_home_metrics(self):
        """Reload the home counters from SQLite on a worker thread and apply them on the UI thread."""
        self._metrics_refresh.request()

    def _metrics_refresh_job(self):
        try:
            metrics = DatabaseManager.get_instance(self.config_dir).get_metrics()
        except Exception as e:
            print(f"Notice: home metrics update skipped: {e}")
            return
        Clock.schedule_once(lambda dt: self._apply_home_metrics(metrics), 0)

    def _apply_home_metrics(self, metrics):
        try:
            if hasattr(self.root, 'ids') and 'home_scr' in self.root.ids:
                home = self.root.ids.home_scr
                home.metric_sent_today = str(metrics.get("sent_today", 0))
                home.metric_success_rate = f"{metrics.get('success_rate', 100.0)}%"
                home.metric_queue = str(metrics.get("queue_depth", 0))
        except Exception as e:
            print(f"Notice: home metrics update skipped: {e}")

    def refresh_settings_view(self):
        self.is_settings_refreshing = True
        try:
            scr = self.root.ids.settings_scr.ids
            if "auto_start_sw" in scr:
                scr.auto_start_sw.active = self.config_template.get("boot", False)
            if "port_no_inp" in scr:
                scr.port_no_inp.text = str(self.config_template.get("port", 9292))
            if "wakelock_sw" in scr:
                scr.wakelock_sw.active = self.config_template.get("wakelock", True)
            if "dark_theme_sw" in scr:
                scr.dark_theme_sw.active = (self.config_template.get("theme") == "Dark")
            if "reduce_motion_sw" in scr:
                scr.reduce_motion_sw.active = (self.config_template.get("motion") == motion_policy.PREF_ON)
            if "dynamic_color_sw" in scr:
                supported = dynamic_color.is_supported()
                scr.dynamic_color_sw.disabled = not supported
                scr.dynamic_color_sw.active = bool(self.config_template.get("dynamic_color")) and supported
            if "auto_update_sw" in scr:
                scr.auto_update_sw.active = self.config_template.get("auto_update", True)
            if "current_version_lbl" in scr:
                scr.current_version_lbl.text = f"Current: v{__version__}"
            self.update_sim_slot_ui()
        finally:
            self.is_settings_refreshing = False

    def confirm_reset_settings(self, instance=None):
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Cancel"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            MDButton(
                MDButtonText(text="Reset", theme_text_color="Custom", text_color=self.ui.error),
                style="text",
                on_release=self.reset_settings
            ),
            spacing="8dp",
        )
        self.show_text_dialog(
            "Reset Settings",
            "Reset all settings to default values (Port 9292, Auto-start disabled)?",
            None,
            buttons
        )

    def reset_settings(self, instance=None):
        self.txt_dialog_closer()
        self.config_template = {
            "app": "opensms",
            "port": 9292,
            "boot": False,
            "wakelock": True,
            "theme": "Light",
            "dynamic_color": False,
            "motion": motion_policy.PREF_AUTO,
            "auto_update": True,
            "sim_slot": -1,
            "bind_mode": BIND_ALL,
            "server_desired": "stop",
            "ts_embedded": "down",
            "ts_forget_id": self.config_template.get("ts_forget_id", 0),
            "tailscale": {}
        }
        self.req_template["port"] = 9292
        self.req_template["bind"] = BIND_ALL
        self.theme_cls.theme_style = "Light"
        self.apply_dynamic_color()
        self.apply_motion()
        self.refresh_settings_view()
        self.update_network_addresses()
        Thread(target=self.write_app_conf, daemon=True).start()
        Thread(target=self.write_request, daemon=True).start()
        Clock.schedule_once(lambda dt: self.show_toast_msg("Settings reset to defaults."))


    ## UI helpers & dialogs
    def show_toast_msg(self, message, is_error=False, duration=3):
        def _do_toast(dt=None):
            try:
                from kivymd.uix.snackbar import MDSnackbar, MDSnackbarText
                bg_color = tuple(self.ui.go if not is_error else self.ui.danger)
                MDSnackbar(
                    MDSnackbarText(text=message),
                    y=dp(24),
                    orientation="horizontal",
                    pos_hint={"center_x": 0.5},
                    background_color=bg_color,
                ).open()
            except Exception as e:
                print(f"Toast [{message}]: {e}")

        if threading.current_thread() is threading.main_thread():
            _do_toast()
        else:
            Clock.schedule_once(_do_toast, 0)

    def show_text_dialog(
            self,
            title,
            text="",
            custom_content: MDDialogContentContainer | None = None,
            buttons: MDDialogButtonContainer | None = None
        ):
        def _do_dialog(dt=None):
            if self.txt_dialog:
                self.txt_dialog_closer()

            # BUG-06 fix: Only pass non-None widgets to MDDialog
            widgets = [
                MDDialogHeadlineText(text=title),
                MDDialogSupportingText(text=text)
            ]
            if custom_content:
                widgets.append(custom_content)
            if buttons:
                widgets.append(buttons)

            self.txt_dialog = MDDialog(*widgets)
            self.txt_dialog.open()

        if threading.current_thread() is threading.main_thread():
            _do_dialog()
        else:
            Clock.schedule_once(_do_dialog, 0)

    def txt_dialog_closer(self, instance=None):
        def _do_close(dt=None):
            if self.txt_dialog:
                try:
                    self.txt_dialog.dismiss()
                except Exception:
                    pass
                self.txt_dialog = None

        if threading.current_thread() is threading.main_thread():
            _do_close()
        else:
            Clock.schedule_once(_do_close, 0)

    ## Test SMS Dialog
    def show_test_sms_dialog(self, instance=None):
        from kivymd.uix.label import MDLabel
        from kivymd.uix.textfield import MDTextFieldHintText
        phone_input = MDTextField(
            MDTextFieldHintText(text="Phone Number (e.g. +94755953683)"),
            mode="outlined",
            input_type="tel",
            text="",
            size_hint_y=None,
            height=dp(56)
        )
        msg_input = MDTextField(
            MDTextFieldHintText(text="Message text"),
            mode="outlined",
            input_type="text",
            multiline=True,
            text="Hello from OpenSMS test!",
            size_hint_y=None,
            height=dp(72)
        )

        calc_init = calculate_sms_segments(msg_input.text)
        metrics_lbl = MDLabel(
            text=f"{calc_init['length']} chars • {calc_init['segments']} segment(s) ({calc_init['encoding']})",
            font_style="Label",
            role="small",
            theme_text_color="Secondary",
            adaptive_height=True
        )

        def on_msg_change(inst, val):
            c = calculate_sms_segments(val)
            metrics_lbl.text = f"{c['length']} chars • {c['segments']} segment(s) ({c['encoding']})"

        msg_input.bind(text=on_msg_change)

        content_box = MDBoxLayout(
            phone_input,
            msg_input,
            metrics_lbl,
            orientation="vertical",
            spacing=dp(10),
            adaptive_height=True
        )
        content_container = MDDialogContentContainer(content_box)

        sent = {"done": False}
        send_btn = MDButton(
            MDButtonText(text="Send SMS", theme_text_color="Custom", text_color=self.ui.success),
            style="text"
        )

        def do_send(inst):
            if sent["done"]:
                return
            sent["done"] = True
            send_btn.disabled = True
            # The test message goes through the gateway queue like any other, so it shows up in Messages
            # with its real status (it no longer bypasses the message table).
            from services.outbox import write_outbox
            if not self.require_gateway_service():
                sent["done"] = False
                send_btn.disabled = False
                return
            try:
                write_outbox(self.config_dir, phone_input.text, msg_input.text,
                             self.config_template.get("sim_slot", -1))
            except (ValueError, OSError) as e:
                sent["done"] = False
                send_btn.disabled = False
                self.show_toast_msg(f"Cannot send: {e}", is_error=True)
                return
            self.txt_dialog_closer()
            self.show_toast_msg("Test SMS queued. Open Messages to follow its status.")

        send_btn.bind(on_release=do_send)

        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Cancel"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            send_btn,
            spacing="8dp",
        )
        self.show_text_dialog(
            "Send Test SMS",
            "Verify your cellular carrier, SIM card, and SMS permissions directly.",
            content_container,
            buttons
        )

    ## VPN & Remote Access Guide Dialog
    def show_vpn_guide_dialog(self, instance=None):
        self.goto_tailscale_screen()

    def show_about_dialog(self, instance=None):
        about_text = (
            f"OpenSMS v{__version__}\n\n"
            "An open-source solution to host an SMS API gateway on your Android device.\n\n"
            "• Privacy focused, no ads, no trackers\n"
            "• Compatible with Android 7.0 (API 24) to Android 15+\n"
            "• Tailscale WireGuard Mesh integration for multi-network cross-connect\n"
            "• Supports local Wi-Fi, VPN mesh, and multi-network routing"
        )
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Close"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            spacing="8dp",
        )
        self.show_text_dialog(
            "About OpenSMS",
            about_text,
            None,
            buttons
        )

    ## Auto-Update Subsystem
    def check_for_updates_background(self, show_toast_if_latest=False):
        """Query GitHub Releases API in background."""
        res = UpdateManager.check_for_updates(__version__)
        if res.get("success"):
            if res.get("has_update"):
                self.latest_update_info = res
                def update_banner(dt):
                    if hasattr(self.root, 'ids') and 'home_scr' in self.root.ids:
                        home = self.root.ids.home_scr
                        home.has_update = True
                        home.update_banner_text = f"⚡ Update Available • v{res.get('latest_version')} (Tap to Install)"
                Clock.schedule_once(update_banner)
                if show_toast_if_latest:
                    Clock.schedule_once(lambda dt: self.show_update_dialog(res))
            else:
                if show_toast_if_latest:
                    Clock.schedule_once(lambda dt: self.show_toast_msg(f"OpenSMS is up to date (v{__version__})"))
        else:
            if show_toast_if_latest:
                err = res.get("error", "Failed to check for updates")
                Clock.schedule_once(lambda dt: self.show_toast_msg(err, is_error=True))

    def check_for_updates_manually(self, instance=None):
        self.show_toast_msg("Checking for updates...")
        Thread(target=lambda: self.check_for_updates_background(show_toast_if_latest=True), daemon=True).start()

    def check_for_updates_from_drawer(self):
        self.close_nav_drawer()
        self.check_for_updates_manually()

    def open_update_dialog_from_banner(self, instance=None):
        if self.latest_update_info and self.latest_update_info.get("has_update"):
            self.show_update_dialog(self.latest_update_info)
        else:
            self.check_for_updates_manually()

    def show_update_dialog(self, update_info: dict):
        self.txt_dialog_closer()
        latest_ver = update_info.get("latest_version", "unknown")
        release_name = update_info.get("release_name", f"OpenSMS v{latest_ver}")
        notes = update_info.get("release_notes", "").strip()
        apk_size = update_info.get("apk_size", 0)
        size_txt = f" • {round(apk_size / (1024 * 1024), 1)} MB" if apk_size > 0 else ""

        dialog_text = f"New version v{latest_ver}{size_txt} is available!\n\n"
        if notes:
            trimmed_notes = notes[:280] + ("..." if len(notes) > 280 else "")
            dialog_text += f"What's New:\n{trimmed_notes}"

        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(
                MDButtonText(text="Later"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
            MDButton(
                MDButtonText(text="View on GitHub"),
                style="text",
                on_release=lambda x: self.open_url_browser(update_info.get("html_url", ""))
            ),
            MDButton(
                MDButtonText(text="Install Update", theme_text_color="Custom", text_color=self.ui.success),
                style="text",
                on_release=lambda x: self.start_download_and_install(update_info)
            ),
            spacing="8dp",
        )
        self.show_text_dialog(
            f"Update Available: v{latest_ver}",
            dialog_text,
            None,
            buttons
        )

    def start_download_and_install(self, update_info: dict):
        self.txt_dialog_closer()
        if getattr(self, "_downloading_update", False):
            self.show_toast_msg("An update download is already in progress.")
            return

        apk_url = update_info.get("apk_url")
        if not apk_url:
            self.show_toast_msg("No APK asset in release. Opening GitHub release page...")
            self.open_url_browser(update_info.get("html_url", ""))
            return

        dest_dir = os.path.join(str(self.internal_storage), "updates")
        target_file = os.path.join(dest_dir, f"OpenSMS-v{update_info.get('latest_version')}.apk")
        self.show_toast_msg(f"Downloading v{update_info.get('latest_version')} in background...")
        self._downloading_update = True

        def dl_worker():
            try:
                last_reported = [0.0]
                last_pct = [0]

                def progress(percent, dl_bytes, total_bytes):
                    now = time.time()
                    pct_int = int(percent)
                    if (pct_int >= last_pct[0] + 25 or (now - last_reported[0] >= 3.0 and pct_int != last_pct[0])):
                        last_reported[0] = now
                        last_pct[0] = pct_int
                        Clock.schedule_once(lambda dt, p=pct_int: self.show_toast_msg(f"Downloading update: {p}%"))

                res = UpdateManager.download_apk(apk_url, target_file, progress_callback=progress,
                                                 expected_sha256=update_info.get("apk_sha256"))
                allowed, note = install_gate(res)
                if res.get("success") and not allowed:
                    try:
                        os.remove(res.get("file_path", target_file))   # never leave an unverified APK lying around
                    except OSError:
                        pass
                    Clock.schedule_once(lambda dt: self.show_toast_msg(note, is_error=True))
                elif res.get("success"):
                    Clock.schedule_once(lambda dt: self.show_toast_msg(note))

                    def _on_status(kind, text):
                        Clock.schedule_once(lambda dt: self.show_toast_msg(text, is_error=(kind == "error")))
                        if kind == "error" and "settings" in str(text).lower() and platform == "android":
                            Clock.schedule_once(lambda dt: UpdateManager.open_install_permission_settings(), 2.0)

                    inst = UpdateManager.install_apk(target_file, on_status=_on_status)
                    if not inst.get("success"):
                        Clock.schedule_once(lambda dt: self.show_toast_msg(inst.get("error", "Installation error"), is_error=True))
                else:
                    Clock.schedule_once(lambda dt: self.show_toast_msg(res.get("error", "Download failed"), is_error=True))
            finally:
                self._downloading_update = False

        Thread(target=dl_worker, daemon=True).start()

    def open_url_browser(self, url: str):
        self.txt_dialog_closer()
        if not url:
            return
        if platform == "android":
            try:
                Intent = autoclass('android.content.Intent')
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                activity = PythonActivity.mActivity
                intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                activity.startActivity(intent)
                return
            except Exception as e:
                print(f"Error opening browser URL: {e}")
        import webbrowser
        webbrowser.open(url)

    ## Navigation Drawer helpers
    def toggle_nav_drawer(self):
        try:
            if hasattr(self.root, 'ids') and 'nav_drawer' in self.root.ids:
                self.root.ids.nav_drawer.set_state("toggle")
        except Exception as e:
            print(f"Error toggling nav drawer: {e}")

    def close_nav_drawer(self):
        try:
            if hasattr(self.root, 'ids') and 'nav_drawer' in self.root.ids:
                self.root.ids.nav_drawer.set_state("close")
        except Exception:
            pass

    ## Tailscale in-app config persistence
    def set_bind_mode(self, mode: str, confirmed: bool = False):
        """Choose which network the API listens on: all / tailscale / localhost."""
        mode = normalize_bind_mode(mode)
        if mode == self.config_template.get("bind_mode", BIND_ALL):
            return
        if mode != BIND_ALL and not confirmed:
            msg = {
                "tailscale": "Only devices on your tailnet will be able to reach the API. If Tailscale is not "
                             "connected the server will not start (it never falls back to Wi-Fi/LAN).",
                "localhost": "Only this phone will be able to reach the API. Other devices, including over "
                             "Tailscale, will be locked out until you change this back.",
            }[mode]
            buttons = MDDialogButtonContainer(
                Widget(),
                MDButton(MDButtonText(text="Cancel"), style="text", on_release=self.txt_dialog_closer),
                MDButton(
                    MDButtonText(text="Apply", theme_text_color="Custom", text_color=self.ui.success),
                    style="text",
                    on_release=lambda x: (self.txt_dialog_closer(x), self.set_bind_mode(mode, confirmed=True)),
                ),
                spacing="8dp",
            )
            self.show_text_dialog("Change listening mode?", msg, None, buttons)
            return
        self.config_template["bind_mode"] = mode
        self.req_template["bind"] = mode
        Thread(target=self.write_app_conf, daemon=True).start()
        Thread(target=self.write_request, daemon=True).start()
        self.update_network_addresses()
        if "tailscale_scr" in self.root.ids:
            self.root.ids.tailscale_scr.update_tailscale_info(port=self.req_template.get("port", 9292))
        self.show_toast_msg({"all": "Listening on all networks",
                             "tailscale": "Listening on Tailscale only",
                             "localhost": "Listening on this device only"}[mode])

    def copy_endpoint_url_from_drawer(self):
        self.close_nav_drawer()
        self.copy_endpoint_url()

    def toggle_theme_from_drawer(self):
        self.close_nav_drawer()
        new_active = (self.theme_style != "Dark")
        try:
            if hasattr(self.root, 'ids') and 'settings_scr' in self.root.ids:
                sw = self.root.ids.settings_scr.ids.dark_theme_sw
                sw.active = new_active
            else:
                self.toggle_theme(None, new_active)
        except Exception:
            self.toggle_theme(None, new_active)

    def show_key_help_dialog(self, instance=None):
        help_text = (
            "How OpenSMS works with Tailscale:\n\n"
            "1. Install the Tailscale app, sign in and connect. OpenSMS does not join your tailnet "
            "itself and never asks for a Tailscale key.\n\n"
            "2. OpenSMS then sees the Tailscale address (100.x.y.z) of this phone and shows it here. "
            "Use that address from your other devices: http://<address>:<port>/sms/\n\n"
            "3. To keep the API off Wi-Fi/LAN, set the listening mode to 'Tailscale only'.\n\n"
            "Android allows only one VPN at a time, so another VPN will switch Tailscale off."
        )
        buttons = MDDialogButtonContainer(
            Widget(),
            MDButton(MDButtonText(text="Close"), style="text", on_release=self.txt_dialog_closer),
            MDButton(
                MDButtonText(text="Open Tailscale", theme_text_color="Custom", text_color=self.ui.info),
                style="text",
                on_release=lambda x: (self.txt_dialog_closer(x), self.open_or_install_tailscale())
            ),
            spacing="8dp",
        )
        self.show_text_dialog("Tailscale Setup Guide", help_text, None, buttons)

    def goto_tailscale_screen(self, instance=None):
        self.close_nav_drawer()
        self.go_to_screen("Mesh")

    def goto_logs_screen(self, instance=None):
        self.close_nav_drawer()
        self.go_to_screen("Logs")

    def open_test_sms_from_drawer(self, instance=None):
        self.close_nav_drawer()
        self.show_test_sms_dialog()

    def open_about_from_drawer(self, instance=None):
        self.close_nav_drawer()
        self.show_about_dialog()

    def open_or_install_tailscale(self, instance=None):
        """Open Tailscale app if installed, or open Google Play Store / download page."""
        if platform == "android":
            # An explicit launcher intent works even when Android 11+ package visibility hides the app from
            # getLaunchIntentForPackage(); it raises if Tailscale is not installed -> store fallback below.
            # (device-untested)
            try:
                Intent = autoclass('android.content.Intent')
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                currentActivity = PythonActivity.mActivity
                launch = Intent(Intent.ACTION_MAIN)
                launch.addCategory(Intent.CATEGORY_LAUNCHER)
                launch.setPackage("com.tailscale.ipn")
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                currentActivity.startActivity(launch)
                self.show_toast_msg("Opening Tailscale...")
                return
            except Exception as e:
                print(f"Tailscale launch notice: {e}")

            # Fallback to Play Store on Android
            try:
                Intent = autoclass('android.content.Intent')
                Uri = autoclass('android.net.Uri')
                PythonActivity = autoclass('org.kivy.android.PythonActivity')
                currentActivity = PythonActivity.mActivity
                marketIntent = Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=com.tailscale.ipn"))
                currentActivity.startActivity(marketIntent)
                self.show_toast_msg("Opening Play Store for Tailscale...")
                return
            except Exception:
                try:
                    Intent = autoclass('android.content.Intent')
                    Uri = autoclass('android.net.Uri')
                    PythonActivity = autoclass('org.kivy.android.PythonActivity')
                    currentActivity = PythonActivity.mActivity
                    webIntent = Intent(Intent.ACTION_VIEW, Uri.parse("https://tailscale.com/download/android"))
                    currentActivity.startActivity(webIntent)
                    return
                except Exception as ex:
                    print(f"Error opening Tailscale url: {ex}")
        else:
            import webbrowser
            webbrowser.open("https://tailscale.com/download")
            self.show_toast_msg("Opening Tailscale download page...")

    def show_quick_connect_dialog(self, instance=None):
        endpoint, net_type = self._get_active_endpoint()
        base_url = endpoint.rstrip("/sms/")
        curl_cmd = (
            f"curl -X POST '{endpoint}' \\\n"
            f"  -H 'Content-Type: application/json' \\\n"
            f"  -H 'Authorization: Bearer YOUR_API_KEY' \\\n"
            f"  -d '{{\"number\": \"+1234567890\", \"text\": \"Hello!\"}}'"
        )
        content_text = (
            f"Gateway Base URL:\n{base_url}\n\n"
            f"Network: {net_type}\n\n"
            "Authentication:\n"
            "Include your API key as a Bearer token in the Authorization header:\n"
            "Authorization: Bearer <key>\n\n"
            f"Sample cURL:\n{curl_cmd}"
        )
        buttons = stacked_actions([
            MDButton(
                MDButtonText(text="Copy URL"),
                style="text",
                on_release=lambda *_: (Clipboard.copy(base_url), self.show_toast_msg("Base URL copied"))
            ),
            MDButton(
                MDButtonText(text="Copy cURL"),
                style="text",
                on_release=lambda *_: (Clipboard.copy(curl_cmd), self.show_toast_msg("cURL command copied"))
            ),
            MDButton(
                MDButtonText(text="Close"),
                style="text",
                on_release=self.txt_dialog_closer
            ),
        ])
        self.show_text_dialog(
            "Quick Connect",
            content_text,
            None,
            buttons
        )

    def go_to_screen(self, screen: str):
        self.close_nav_drawer()
        self.root.ids.screen_manager.current = screen
        target_tab = "Settings" if screen in ("System", "Logs") else screen
        try:
            bar = self.root.ids.btm_nav_bar
            for child in bar.children:
                if hasattr(child, "text"):
                    child.active = (child.text == target_tab)
        except Exception:
            pass

    def set_nav_back_mode(self, show_back: bool):
        """Toggle between hamburger menu icon and back arrow icon in TopAppBar."""
        try:
            if hasattr(self, 'root') and hasattr(self.root, 'ids'):
                if 'top_menu_btn' in self.root.ids:
                    self.root.ids.top_menu_btn.disabled = show_back
                    self.root.ids.top_menu_btn.opacity = 0 if show_back else 1
                if 'top_back_btn' in self.root.ids:
                    self.root.ids.top_back_btn.disabled = not show_back
                    self.root.ids.top_back_btn.opacity = 1 if show_back else 0
        except Exception:
            pass

    def on_main_screen_entry(self, instance=None):
        self.screen_title = "OpenSMS • Gateway"
        self.set_nav_back_mode(False)
        self.update_network_addresses()
        self.update_home_metrics()

    def on_tailscale_screen_entry(self, instance=None):
        self.screen_title = "OpenSMS • Mesh"
        self.set_nav_back_mode(False)
        port = self.req_template.get("port", 9292)
        if "tailscale_scr" in self.root.ids:
            self.root.ids.tailscale_scr.update_tailscale_info(port=port)

    def _plain_screen_entry(self, title: str):
        self.screen_title = title
        self.set_nav_back_mode(False)

    def on_messages_entry(self, instance=None):
        self._plain_screen_entry("OpenSMS • Messages")

    def on_system_entry(self, instance=None):
        self.screen_title = "OpenSMS • System"
        self.set_nav_back_mode(True)

    def on_api_entry(self, instance=None):
        self._plain_screen_entry("OpenSMS • API Keys")

    def on_settings_entry(self, instance=None):
        self.screen_title = "OpenSMS • Settings"
        self.set_nav_back_mode(False)
        self.refresh_settings_view()

    def on_logs_screen_entry(self, right_dot_menu=None, top_back_btn=None):
        self.screen_title = "OpenSMS • API Logs"
        self.set_nav_back_mode(True)
        if "log_scr" in self.root.ids:
            self.root.ids.log_scr.log_show(right_dot_menu, top_back_btn)

    def back_button_action(self, instance=None):
        if self.root.ids.screen_manager.current in ["Settings", "Logs", "Mesh", "System", "API", "Messages"]:
            self.go_to_screen("SMS")

    def events(self, instance, keyboard, keycode, text, modifiers):
        """Handle mobile device back button."""
        if keyboard in (1001, 27):
            return self.perform_back()
        return False

    def _drawer_open(self) -> bool:
        try:
            return hasattr(self.root, 'ids') and 'nav_drawer' in self.root.ids and self.root.ids.nav_drawer.state == "open"
        except Exception:
            return False

    def back_would_navigate(self) -> bool:
        """True while Back has something to do inside the app (so the system must not take it)."""
        return back_nav.back_action(bool(self.txt_dialog), self._drawer_open(), self.root.ids.screen_manager.current) is not None

    def perform_back(self) -> bool:
        """Close a dialog, then the drawer, then go back one screen. False at the home screen (the system leaves the app)."""
        action = back_nav.back_action(bool(self.txt_dialog), self._drawer_open(), self.root.ids.screen_manager.current)
        if action == "dialog":
            self.txt_dialog_closer()
        elif action == "drawer":
            self.close_nav_drawer()
        elif action == "screen":
            self.back_button_action()
        return action is not None

    def on_stop(self):
        # The gateway is a background service: closing or swiping away the app leaves it running.
        # It only stops when the user presses Stop Server.
        print("Exiting app (the gateway service keeps running)...")

    def on_switch_tabs(
            self,
            bar: MDNavigationBar,
            item: MDNavigationItem,
            item_icon: str,
            item_text: str,
        ):
        self.go_to_screen(item_text)

if __name__ == '__main__':
    OpenSmsApp().run()

