"""One network scan -> everything the home and Tailscale screens show (pure; safe to run on a worker thread)."""
from services.tailscaleSvc import BIND_ALL, TailscaleService


def build_snapshot(port: int, bind_mode: str, emb_status: dict, ts=TailscaleService) -> dict:
    """
    Scans the device network exactly once (`ts.scan(0)`); the status and the preferred endpoint are then derived from
    that scan (`max_age=None`). Mirrors the logic that used to live in OpenSmsApp.update_network_addresses.
    """
    net_info, _vpn = ts.scan(0.0)
    ts_status = ts.get_status(max_age=None)
    emb_status = emb_status or {}
    emb_connected = emb_status.get("state") == "connected"
    emb_ip = emb_status.get("ip") or (emb_status.get("addresses") or [None])[0]

    endpoint, net_type = ts.get_preferred_endpoint(port, bind_mode or BIND_ALL, max_age=None)
    if emb_connected and emb_ip and not ts_status.get("connected"):
        net_type = "Tailscale (embedded)"
        endpoint = f"http://{emb_ip}:{port}/sms/"

    detected = list(net_info.get("all_ips") or ["127.0.0.1"])
    all_ips = list(ts_status.get("all_ips") or detected)
    if emb_ip and emb_ip not in all_ips:
        all_ips.append(emb_ip)
    return {
        "detected_ips": detected,
        "all_ips": all_ips,
        "mesh_connected": bool(ts_status.get("connected")),
        "emb_connected": emb_connected,
        "is_ts_connected": bool(ts_status.get("connected") or emb_connected),
        "active_ts_ip": ts_status.get("ip") or (emb_ip if emb_connected else None),
        "endpoint": endpoint,
        "net_type": net_type,
    }
