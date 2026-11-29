"""Run a refresh job off the UI thread without piling up threads.

`request()` starts the job in a worker thread. A request that arrives while the job is running is not lost: the job
runs once more right after it finishes, so the newest settings (port, bind mode...) always win. Used for the periodic
network/metrics refreshes that used to block the Kivy UI thread.
"""
import threading


class Coalescer:
    def __init__(self, job, spawn=None):
        self._job = job
        self._lock = threading.Lock()
        self._running = False
        self._again = False
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, daemon=True).start())

    def request(self) -> bool:
        """True if a worker was started, False if one is already running (it will run again when done)."""
        with self._lock:
            if self._running:
                self._again = True
                return False
            self._running = True
        self._spawn(self._loop)
        return True

    def _loop(self):
        while True:
            try:
                self._job()
            except Exception as e:  # a failing refresh must never kill the loop or leave `_running` stuck
                print(f"Notice: background refresh failed: {e}")
            with self._lock:
                if self._again:
                    self._again = False
                    continue
                self._running = False
                return
