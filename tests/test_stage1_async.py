"""Stage 1: network scans and DB/file work stay off the UI thread; one scan per refresh instead of five."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import tailscaleSvc as T  # noqa: E402
from services.asyncRefresh import Coalescer  # noqa: E402
from services.exportSvc import write_messages_csv  # noqa: E402
from services.netSnapshot import build_snapshot  # noqa: E402

TS_NET = {"all_ips": ["100.101.2.3", "192.168.1.20"], "local_ip": "192.168.1.20", "tailscale_ip": "100.101.2.3",
          "interfaces": [{"name": "tun0", "ip": "100.101.2.3", "type": "tailscale", "is_tailscale": True},
                         {"name": "wlan0", "ip": "192.168.1.20", "type": "wifi", "is_tailscale": False}]}
TS_VPN = [{"interface": "tun0", "addresses": ["100.101.2.3"]}]


@pytest.fixture()
def scans(monkeypatch):
    calls = {"net": 0, "vpn": 0}

    def net():
        calls["net"] += 1
        return dict(TS_NET)

    def vpn():
        calls["vpn"] += 1
        return list(TS_VPN)
    monkeypatch.setattr(T, "get_network_interfaces_info", net)
    monkeypatch.setattr(T, "get_vpn_networks", vpn)
    T.reset_scan_cache()
    yield calls
    T.reset_scan_cache()


# ---------------------------------------------------------------- scan cache
def test_default_behaviour_is_unchanged_every_call_scans(scans):
    T.TailscaleService.get_status()
    T.TailscaleService.get_status()
    assert scans == {"net": 2, "vpn": 2}


def test_max_age_none_reuses_the_last_scan_and_only_scans_when_empty(scans):
    T.TailscaleService.get_status(max_age=None)       # cold cache: one scan
    T.TailscaleService.get_status(max_age=None)
    T.TailscaleService.get_preferred_endpoint(9292, "all", max_age=None)
    assert scans == {"net": 1, "vpn": 1}


def test_max_age_window_expires(scans, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(T.time, "monotonic", lambda: now[0])
    T.TailscaleService.get_status(max_age=5.0)
    now[0] += 4.9
    T.TailscaleService.get_status(max_age=5.0)
    assert scans["net"] == 1
    now[0] += 0.2
    T.TailscaleService.get_status(max_age=5.0)
    assert scans["net"] == 2


def test_cached_scan_is_still_classified_with_the_requested_bind_mode(scans):
    T.TailscaleService.scan(0)
    assert T.TailscaleService.get_preferred_endpoint(9292, "all", max_age=None)[0] == "http://100.101.2.3:9292/sms/"
    assert T.TailscaleService.get_preferred_endpoint(9292, "localhost", max_age=None)[0] == "http://127.0.0.1:9292/sms/"
    assert scans["net"] == 1


def test_vpn_failure_is_cached_as_unknown_not_raised(monkeypatch):
    monkeypatch.setattr(T, "get_network_interfaces_info", lambda: dict(TS_NET))

    def boom():
        raise RuntimeError("no permission")
    monkeypatch.setattr(T, "get_vpn_networks", boom)
    T.reset_scan_cache()
    assert T.TailscaleService.get_status(max_age=None)["state"] in ("connected", "disconnected", "unknown", "other_vpn")


# ---------------------------------------------------------------- snapshot
def test_snapshot_does_one_scan_and_matches_the_old_label_logic(scans):
    snap = build_snapshot(9292, "all", {})
    assert scans == {"net": 1, "vpn": 1}
    assert snap["is_ts_connected"] and snap["active_ts_ip"] == "100.101.2.3"
    assert snap["endpoint"] == "http://100.101.2.3:9292/sms/" and snap["net_type"] == "Tailscale"
    assert snap["detected_ips"] == ["100.101.2.3", "192.168.1.20"]


def test_snapshot_embedded_node_takes_over_when_the_app_is_not_connected(monkeypatch):
    monkeypatch.setattr(T, "get_network_interfaces_info", lambda: {"all_ips": ["192.168.1.20"], "local_ip": "192.168.1.20",
                                                                   "tailscale_ip": None, "interfaces": []})
    monkeypatch.setattr(T, "get_vpn_networks", lambda: [])
    T.reset_scan_cache()
    snap = build_snapshot(9292, "all", {"state": "connected", "ip": "100.64.9.9"})
    assert snap["net_type"] == "Tailscale (embedded)" and snap["endpoint"] == "http://100.64.9.9:9292/sms/"
    assert snap["emb_connected"] and not snap["mesh_connected"] and snap["all_ips"][-1] == "100.64.9.9"


# ---------------------------------------------------------------- coalescer
def test_coalescer_runs_once_and_remembers_a_request_made_while_running():
    runs, pending = [], []
    c = Coalescer(lambda: runs.append(1), spawn=lambda fn: pending.append(fn))
    assert c.request() is True
    assert c.request() is False and c.request() is False      # a worker is "running": only mark dirty
    pending.pop()()                                             # the worker finishes: ONE extra run, not two
    assert len(runs) == 2 and not pending
    assert c.request() is True                                  # idle again


def test_coalescer_survives_a_failing_job():
    state = {"n": 0}

    def job():
        state["n"] += 1
        raise RuntimeError("scan failed")
    pending = []
    c = Coalescer(job, spawn=lambda fn: pending.append(fn))
    c.request()
    pending.pop()()
    assert state["n"] == 1 and c.request() is True


def test_coalescer_picks_up_the_newest_settings_on_the_extra_run():
    seen, settings, pending = [], {"port": 9292}, []

    def job():
        seen.append(settings["port"])
        if len(seen) == 1:               # the user changes the port while the first scan is still running
            settings["port"] = 9393
            assert c.request() is False  # ...and the request is remembered, not dropped

    c = Coalescer(job, spawn=lambda fn: pending.append(fn))
    c.request()
    pending.pop()()
    assert seen == [9292, 9393] and not pending


# ---------------------------------------------------------------- export
class FakeDb:
    def export_messages_csv(self, limit=1000):
        return f"id,text\n1,hello\n#limit={limit}\n"


def test_write_messages_csv(tmp_path):
    dest, data = write_messages_csv(FakeDb(), str(tmp_path))
    assert Path(dest).name == "opensms_export.csv" and Path(dest).read_text(encoding="utf-8") == data
    assert "#limit=1000" in data


# ---------------------------------------------------------------- UI-thread guard (static)
def _scan_calls_without_max_age(path):
    """Calls to get_status / get_preferred_endpoint with no max_age=, outside a function named `worker`."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bad = []

    def visit(node, stack):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack = stack + [node.name]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("get_status", "get_preferred_endpoint") \
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "TailscaleService":
            if "worker" not in stack and not any(k.arg == "max_age" for k in node.keywords):
                bad.append((node.lineno, stack[-1] if stack else "<module>"))
        for child in ast.iter_child_nodes(node):
            visit(child, stack)
    visit(tree, [])
    return bad


@pytest.mark.parametrize("rel", ["main.py", "screens/tailscaleScr.py"])
def test_ui_code_never_triggers_a_fresh_scan_outside_a_worker(rel):
    assert _scan_calls_without_max_age(APP / rel) == []


def test_main_no_longer_scans_or_reads_the_db_directly_in_the_ui_refresh_methods():
    tree = ast.parse((APP / "main.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "OpenSmsApp")
    for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("update_network_addresses", "update_home_metrics")):
        names = {c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                 for c in ast.walk(fn) if isinstance(c, ast.Call)}
        assert names <= {"request"}, (fn.name, names)
