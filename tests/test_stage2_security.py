"""Stage 2: webhook destination guard, updater install gate, CSV export no longer touches the clipboard."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(APP))

from services import urlGuard, webhookSvc  # noqa: E402
from services.shareSvc import share_file  # noqa: E402
from services.updateMgr import install_gate  # noqa: E402


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    monkeypatch.delenv(urlGuard.ALLOW_ENV, raising=False)


# ---------------------------------------------------------------- webhook URL guard
@pytest.mark.parametrize("url", [
    "http://localhost/hook", "http://LOCALHOST./hook", "http://api.localhost/x", "http://127.0.0.1:9292/sms/",
    "http://127.1/", "http://2130706433/", "http://0x7f.0.0.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
    "http://0.0.0.0/", "http://169.254.169.254/latest/meta-data/", "http://[fe80::1]/", "https://224.0.0.1/",
])
def test_blocked_destinations(url):
    assert urlGuard.check_url(url), url


@pytest.mark.parametrize("url", [
    "https://example.com/hook", "https://hooks.example.com:8443/x?y=1", "http://192.168.1.10:8080/h",
    "http://10.0.0.5/h", "http://100.101.2.3/h", "http://[fd7a:115c:a1e0::1]/h", "http://user:pw@example.com/h",
])
def test_lan_tailnet_and_public_destinations_stay_allowed(url):
    assert urlGuard.check_url(url) is None, url


def test_env_override_for_developers(monkeypatch):
    monkeypatch.setenv(urlGuard.ALLOW_ENV, "1")
    assert urlGuard.check_url("http://127.0.0.1:8000/") is None


def test_resolved_check_catches_a_name_that_points_at_loopback(monkeypatch):
    monkeypatch.setattr(urlGuard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))])
    assert "resolves to a blocked address" in urlGuard.check_resolved("https://evil.example.com/h")
    monkeypatch.setattr(urlGuard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    assert urlGuard.check_resolved("https://example.com/h") is None


def test_resolved_check_ignores_unresolvable_names(monkeypatch):
    def boom(*a, **k):
        raise OSError("no dns")
    monkeypatch.setattr(urlGuard.socket, "getaddrinfo", boom)
    assert urlGuard.check_resolved("https://example.com/h") is None


def test_sender_refuses_blocked_destination_without_sending(monkeypatch):
    monkeypatch.setattr(webhookSvc.requests, "post", lambda *a, **k: pytest.fail("must not send"))
    ok, code, err = webhookSvc.send_webhook_request("http://127.0.0.1:9292/sms/", {"event": "x"})
    assert (ok, code) == (False, None) and "loopback" in err


def test_sender_does_not_follow_redirects(monkeypatch):
    seen = {}

    class R:
        status_code = 204

    def post(url, **kw):
        seen.update(kw)
        return R()
    monkeypatch.setattr(webhookSvc.requests, "post", post)
    monkeypatch.setattr(urlGuard.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    assert webhookSvc.send_webhook_request("https://example.com/h", {"event": "x"})[0] is True
    assert seen["allow_redirects"] is False


def test_api_model_rejects_blocked_url_and_keeps_accepting_normal_ones():
    from services.postApi import WebhookCreateData
    with pytest.raises(ValueError):
        WebhookCreateData(url="http://localhost:8000/x")
    assert WebhookCreateData(url="https://hooks.example.com/in").url == "https://hooks.example.com/in"
    assert WebhookCreateData(url="http://192.168.1.10:8080/in").url.endswith("/in")


# ---------------------------------------------------------------- updater gate
def test_gate_allows_only_verified_downloads():
    assert install_gate({"success": True, "verified": True})[0] is True
    allowed, msg = install_gate({"success": True, "verified": False})
    assert allowed is False and "SHA-256" in msg
    assert install_gate({"success": False, "error": "Checksum mismatch"}) == (False, "Checksum mismatch")


def test_main_uses_the_gate_before_install_apk():
    src = (APP / "main.py").read_text(encoding="utf-8")
    assert src.index("install_gate(res)") < src.index("UpdateManager.install_apk(target_file")


# ---------------------------------------------------------------- CSV export
def test_share_file_is_false_off_android(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a")
    assert share_file(str(f)) is False


@pytest.mark.parametrize("rel", ["screens/messages.py", "screens/system.py"])
def test_csv_export_never_copies_message_data_to_the_clipboard(rel):
    tree = ast.parse((APP / rel).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "export_csv")
    calls = [ast.unparse(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call)]
    assert "Clipboard.copy" not in calls and "share_file" in calls
