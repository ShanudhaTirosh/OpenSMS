"""The adb output parsers in tools/baseline_metrics.py (pure functions, no device needed)."""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import baseline_metrics as B  # noqa: E402


def test_parse_am_start():
    out = "Starting: Intent { cmp=com.shanutechx.opensms/org.kivy.android.PythonActivity }\nStatus: ok\nLaunchState: COLD\n" \
          "Activity: com.shanutechx.opensms/org.kivy.android.PythonActivity\nTotalTime: 1834\nWaitTime: 1850\nComplete\n"
    assert B.parse_am_start(out) == {"total_ms": 1834, "wait_ms": 1850, "launch_state": "COLD"}
    assert B.parse_am_start("garbage") == {"total_ms": None, "wait_ms": None, "launch_state": None}


def test_parse_meminfo_both_formats():
    assert B.parse_meminfo_pss_kb("   TOTAL PSS:   163,872            TOTAL RSS:   246236") == 163872
    assert B.parse_meminfo_pss_kb("          TOTAL   120400   110000    5000") == 120400
    assert B.parse_meminfo_pss_kb("No process found") is None


def test_logcat_ready_ms():
    log = ("1763800000.100 1000 1000 I ActivityTaskManager: START u0 {cmp=com.shanutechx.opensms/org.kivy.android.PythonActivity}\n"
           "1763800001.250 2000 2000 I python  : Android SDK version: 34\n"
           "1763800002.600 2000 2000 I python  : Init success...\n")
    assert B.parse_logcat_ready_ms(log) == 2500
    assert B.parse_logcat_ready_ms("1.0 x Init success...\n") is None


def test_pick_surface_layer_prefers_the_surfaceview():
    listing = "Background for SurfaceView[com.shanutechx.opensms/org.kivy.android.PythonActivity]#1\n" \
              "SurfaceView[com.shanutechx.opensms/org.kivy.android.PythonActivity]#0(BLAST)\n" \
              "com.shanutechx.opensms/org.kivy.android.PythonActivity#0\nStatusBar#0\n"
    assert B.pick_surface_layer(listing).startswith("SurfaceView[com.shanutechx.opensms")
    assert B.pick_surface_layer("StatusBar#0\n") is None


def test_sf_latency_and_frame_stats():
    p = 16_666_667
    rows = []
    t = 1_000_000_000
    for i in range(60):
        t += p * (3 if i in (20, 40) else 1)  # two dropped-frame gaps of 3 refreshes
        rows.append(f"{t - 1000} {t} {t + 1000}")
    rows.append(f"0 {B.INT64_MAX} 0")  # invalid slot is ignored
    refresh, stamps = B.parse_sf_latency(str(p) + "\n" + "\n".join(rows))
    assert refresh == p and len(stamps) == 60
    s = B.frame_stats(refresh, stamps)
    assert s["frames"] == 59 and s["janky_frames"] == 2 and s["refresh_hz"] == 60.0
    assert s["p50_ms"] == 16.7 and s["p99_ms"] > 40


def test_frame_stats_ignores_idle_gaps_and_handles_empty():
    p = 16_666_667
    stamps = [1_000_000_000, 1_000_000_000 + p, 1_000_000_000 + p + 5_000_000_000, 1_000_000_000 + 2 * p + 5_000_000_000]
    s = B.frame_stats(p, stamps)
    assert s["frames"] == 2 and s["janky_frames"] == 0
    assert B.frame_stats(p, []) == {"frames": 0}
    assert B.parse_sf_latency("") == (None, [])


def test_apk_breakdown(tmp_path):
    apk = tmp_path / "a.apk"
    with zipfile.ZipFile(apk, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("classes.dex", "x" * 1000)
        z.writestr("lib/arm64-v8a/libpython.so", "y" * 4000)
        z.writestr("lib/armeabi-v7a/libpython.so", "z" * 3000)
        z.writestr("AndroidManifest.xml", "<m/>")
    r = B.apk_breakdown(apk)
    assert set(r["native_by_abi"]) == {"arm64-v8a", "armeabi-v7a"}
    assert "lib" in r["compressed_by_dir"] and r["file_bytes"] == apk.stat().st_size
