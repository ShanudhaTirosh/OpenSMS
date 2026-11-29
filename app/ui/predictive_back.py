"""
Predictive back (Android 13+), opt-in at build time.

With `android:enableOnBackInvokedCallback="true"` in the manifest (build flag OPENSMS_PREDICTIVE_BACK=1, see patch_p4a.py)
the system no longer delivers the Back key to the app; it asks a registered OnBackInvokedCallback instead, and plays the
back-to-home preview only when NO callback is registered. So the app registers a callback exactly while it has something to
close or navigate back to (dialog, drawer, inner screen) and unregisters it at the home screen.

If the manifest flag is absent (the default build), `enabled()` is False and this class does nothing: the existing key
handler keeps working unchanged.
"""
from kivy.clock import Clock


class AndroidBackApi:
    """pyjnius wrapper around OnBackInvokedDispatcher. `available()` is False off-Android, below API 33 or when not opted in."""

    def __init__(self):
        self._dispatcher = None
        self._enabled = False
        self._callback = None
        try:
            from kivy.utils import platform
            if platform != "android":
                return
            from jnius import autoclass
            if int(autoclass("android.os.Build$VERSION").SDK_INT) < 33:
                return
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            self._enabled = bool(activity.getApplicationInfo().isOnBackInvokedCallbackEnabled())
            self._dispatcher = activity.getOnBackInvokedDispatcher() if self._enabled else None
        except Exception as e:
            print(f"Notice: predictive back unavailable: {e}")
            self._dispatcher = None

    def available(self) -> bool:
        return self._dispatcher is not None

    def register(self, perform) -> None:
        from jnius import PythonJavaClass, java_method

        class _Callback(PythonJavaClass):
            __javainterfaces__ = ["android/window/OnBackInvokedCallback"]
            __javacontext__ = "app"

            @java_method("()V")
            def onBackInvoked(self):
                Clock.schedule_once(lambda dt: perform(), 0)   # back to the Kivy thread

        self._callback = _Callback()
        self._dispatcher.registerOnBackInvokedCallback(0, self._callback)   # PRIORITY_DEFAULT

    def unregister(self) -> None:
        if self._callback is not None:
            self._dispatcher.unregisterOnBackInvokedCallback(self._callback)
            self._callback = None


class PredictiveBack:
    def __init__(self, should_handle, perform, api=None):
        self._should_handle = should_handle
        self._perform = perform
        self._api = api if api is not None else AndroidBackApi()
        self._registered = False
        self._tick = None

    def enabled(self) -> bool:
        return self._api.available()

    def start(self, interval: float = 0.25) -> None:
        if self.enabled() and self._tick is None:
            self._tick = Clock.schedule_interval(lambda dt: self.refresh(), interval)
            self.refresh()

    def refresh(self) -> None:
        """Register the callback while the app has something to handle, unregister it otherwise."""
        if not self.enabled():
            return
        want = bool(self._should_handle())
        try:
            if want and not self._registered:
                self._api.register(self._perform)
                self._registered = True
            elif not want and self._registered:
                self._api.unregister()
                self._registered = False
        except Exception as e:
            print(f"Notice: predictive back registration failed: {e}")
