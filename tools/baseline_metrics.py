"""
Baseline / regression metrics for the OpenSMS APK, measured with adb on a real device.

    python tools/baseline_metrics.py apk   path/to/opensms.apk
    python tools/baseline_metrics.py start [--runs 10]          # cold start, force-stopped before each run
    python tools/baseline_metrics.py frames [--seconds 20]      # frame pacing while YOU use the app (scroll, switch tabs)
    python tools/baseline_metrics.py memory                     # PSS of the UI process and the gateway service
    python tools/baseline_metrics.py all --apk path/to/opensms.apk --label low-end-A --out baseline/
    (add -s SERIAL when more than one device is attached)

Notes for Kivy: the UI is drawn on an SDL SurfaceView, so `dumpsys gfxinfo` does not see its frames. Frame pacing is
read from SurfaceFlinger's per-layer latency ring instead. `am start -W` reports when Android shows the first window
(the presplash), so "ready_ms" additionally measures until the app logs "Init success..." (end of App.on_start).
Everything that parses adb output is a pure function covered by tests/test_baseline_metrics.py.
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
import time
import zipfile
from pathlib import Path

PACKAGE = "com.shanutechx.opensms"
ACTIVITY = "org.kivy.android.PythonActivity"
INT64_MAX = 9223372036854775807


# ----------------------------------------------------------------------------- pure parsers
def parse_am_start(text: str) -> dict:
    def num(key):
        m = re.search(rf"^{key}:\s*(\d+)", text, re.M)
        return int(m.group(1)) if m else None
    state = re.search(r"^LaunchState:\s*(\w+)", text, re.M)
    return {"total_ms": num("TotalTime"), "wait_ms": num("WaitTime"), "launch_state": state.group(1) if state else None}


def parse_meminfo_pss_kb(text: str):
    m = re.search(r"TOTAL PSS:\s*([\d,]+)", text) or re.search(r"^\s*TOTAL\s+([\d,]+)", text, re.M)
    return int(m.group(1).replace(",", "")) if m else None


def parse_logcat_ready_ms(text: str, package: str = PACKAGE):
    """Milliseconds from the activity START line to the app's 'Init success...' line (logcat -v epoch)."""
    start = ready = None
    for line in text.splitlines():
        m = re.match(r"\s*(\d+\.\d+)\s", line)
        if not m:
            continue
        ts = float(m.group(1))
        if start is None and "START u0" in line and package in line:
            start = ts
        elif start is not None and ready is None and "Init success" in line:
            ready = ts
    return round((ready - start) * 1000) if start is not None and ready is not None else None


def pick_surface_layer(list_output: str, package: str = PACKAGE):
    layers = [l.strip() for l in list_output.splitlines() if package in l]
    surface = [l for l in layers if l.startswith("SurfaceView")]
    return (surface or layers or [None])[0]


def parse_sf_latency(text: str):
    """-> (refresh_period_ns, sorted list of actualPresent timestamps in ns)."""
    lines = [l.split() for l in text.strip().splitlines() if l.strip()]
    if not lines or len(lines[0]) != 1:
        return None, []
    refresh = int(lines[0][0])
    stamps = []
    for cols in lines[1:]:
        if len(cols) != 3:
            continue
        actual = int(cols[1])
        if actual in (0, INT64_MAX) or actual < 0:
            continue
        stamps.append(actual)
    return refresh, sorted(set(stamps))


def frame_stats(refresh_ns: int, stamps: list) -> dict:
    intervals = [(b - a) / 1e6 for a, b in zip(stamps, stamps[1:])]
    # drop gaps longer than 1 s: the screen was idle / the app was in the background, not "slow frames"
    intervals = [i for i in intervals if i < 1000]
    if not intervals or not refresh_ns:
        return {"frames": 0}
    refresh_ms = refresh_ns / 1e6
    janky = sum(1 for i in intervals if i > refresh_ms * 1.5)
    ordered = sorted(intervals)
    pct = lambda p: ordered[min(len(ordered) - 1, int(len(ordered) * p))]
    return {"frames": len(intervals), "refresh_hz": round(1000 / refresh_ms, 1), "janky_frames": janky,
            "janky_pct": round(100 * janky / len(intervals), 2), "p50_ms": round(pct(0.50), 1),
            "p95_ms": round(pct(0.95), 1), "p99_ms": round(pct(0.99), 1)}


def apk_breakdown(apk_path) -> dict:
    """Compressed size per top-level folder and per native ABI: shows what the bytes are spent on."""
    path = Path(apk_path)
    by_dir, by_abi = {}, {}
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            top = info.filename.split("/", 1)[0] if "/" in info.filename else "(root)"
            by_dir[top] = by_dir.get(top, 0) + info.compress_size
            parts = info.filename.split("/")
            if parts[0] == "lib" and len(parts) > 2:
                by_abi[parts[1]] = by_abi.get(parts[1], 0) + info.compress_size
    return {"file_bytes": path.stat().st_size, "compressed_by_dir": dict(sorted(by_dir.items(), key=lambda kv: -kv[1])),
            "native_by_abi": by_abi}


# ----------------------------------------------------------------------------- adb plumbing
class Adb:
    def __init__(self, serial=None):
        self.base = ["adb"] + (["-s", serial] if serial else [])

    def run(self, *args, timeout=60) -> str:
        r = subprocess.run(self.base + list(args), capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
        return r.stdout

    def shell(self, cmd, **kw) -> str:
        return self.run("shell", cmd, **kw)


def measure_start(adb: Adb, runs: int) -> dict:
    results = []
    for _ in range(runs):
        adb.shell(f"am force-stop {PACKAGE}")
        adb.run("logcat", "-c")
        time.sleep(1.0)
        out = adb.shell(f"am start -W -n {PACKAGE}/{ACTIVITY}", timeout=90)
        r = parse_am_start(out)
        time.sleep(6.0)  # let Python finish on_start before reading the log
        r["ready_ms"] = parse_logcat_ready_ms(adb.run("logcat", "-v", "epoch", "-d"))
        results.append(r)
    def agg(key):
        vals = [r[key] for r in results if r.get(key) is not None]
        return {"median": statistics.median(vals), "max": max(vals), "n": len(vals)} if vals else None
    return {"runs": results, "total_ms": agg("total_ms"), "ready_ms": agg("ready_ms")}


def measure_frames(adb: Adb, seconds: int) -> dict:
    layer = pick_surface_layer(adb.shell("dumpsys SurfaceFlinger --list"))
    if not layer:
        return {"error": "no SurfaceFlinger layer for the app; is it in the foreground?"}
    refresh, stamps = None, set()
    print(f"Sampling '{layer}' for {seconds}s. Use the app now: scroll Messages, switch tabs, open dialogs.")
    end = time.time() + seconds
    while time.time() < end:
        refresh, got = parse_sf_latency(adb.shell(f'dumpsys SurfaceFlinger --latency "{layer}"'))
        stamps.update(got)
        time.sleep(1.0)
    return {"layer": layer, **frame_stats(refresh, sorted(stamps))}


def measure_memory(adb: Adb) -> dict:
    out = {}
    for label, proc in (("ui", PACKAGE), ("service", f"{PACKAGE}:service_Opensmssvc")):
        out[f"{label}_pss_kb"] = parse_meminfo_pss_kb(adb.shell(f"dumpsys meminfo {proc}"))
    return out


def device_info(adb: Adb) -> dict:
    get = lambda p: adb.shell(f"getprop {p}").strip()
    return {"model": get("ro.product.model"), "android": get("ro.build.version.release"), "sdk": get("ro.build.version.sdk"),
            "abi": get("ro.product.cpu.abi"), "low_ram": get("ro.config.low_ram") == "true",
            "ram_kb": (re.search(r"MemTotal:\s+(\d+)", adb.shell("cat /proc/meminfo")) or [None, None])[1]}


# ----------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["apk", "start", "frames", "memory", "all"])
    ap.add_argument("apk_path", nargs="?")
    ap.add_argument("-s", "--serial")
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--apk")
    ap.add_argument("--label", default="device")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    result = {}
    if a.command == "apk" or (a.command == "all" and a.apk):
        result["apk"] = apk_breakdown(a.apk_path or a.apk)
    if a.command != "apk":
        adb = Adb(a.serial)
        result["device"] = device_info(adb)
        if a.command in ("start", "all"):
            result["start"] = measure_start(adb, a.runs)
        if a.command in ("frames", "all"):
            result["frames"] = measure_frames(adb, a.seconds)
        if a.command in ("memory", "all"):
            result["memory"] = measure_memory(adb)
    text = json.dumps(result, indent=2)
    print(text)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{a.label}.json").write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
