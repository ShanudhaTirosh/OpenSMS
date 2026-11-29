"""
Webhook destination guard (Stage 2).

The gateway runs on a phone that sits on the user's LAN / tailnet, and webhook URLs can be registered by anyone holding
an `admin` key. Without a check, a webhook could be pointed at the phone itself (127.0.0.1), at link-local services
(169.254.0.0/16, including the cloud-metadata address) or at 0.0.0.0, and the gateway would POST event payloads there.

Blocked: localhost names, loopback, unspecified, link-local, multicast (IPv4 and IPv6, including IPv4-mapped IPv6 and
the odd spellings the OS resolver accepts: 2130706433, 0x7f.1, 127.1).
Deliberately ALLOWED: RFC 1918 LAN addresses and the Tailscale range (100.64.0.0/10), because posting to a server on
your own network is the main use of a webhook on this app.

`check_url` is static (no DNS) so it is safe in request validators. `check_resolved` resolves the host and is meant for
the send path on a worker thread. Developers can set OPENSMS_ALLOW_LOCAL_WEBHOOKS=1 to switch both off.
"""
import ipaddress
import os
import socket
from typing import Optional
from urllib.parse import urlsplit

ALLOW_ENV = "OPENSMS_ALLOW_LOCAL_WEBHOOKS"


def _allowed_by_env() -> bool:
    return os.environ.get(ALLOW_ENV) == "1"


def _as_ip(host: str):
    """host -> ipaddress object, understanding the legacy spellings inet_aton accepts; None for a real hostname."""
    host = host.strip("[]").split("%")[0]
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    if host and all(c in "0123456789abcdefxABCDEFX." for c in host) and (host[0].isdigit()):
        try:
            return ipaddress.ip_address(socket.inet_ntoa(socket.inet_aton(host)))
        except (OSError, ValueError):
            return None
    return None


def _blocked_reason(ip) -> Optional[str]:
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "loopback addresses (this phone itself) are not allowed"
    if ip.is_unspecified:
        return "0.0.0.0 / :: is not a valid destination"
    if ip.is_link_local:
        return "link-local addresses (169.254.x.x, fe80::) are not allowed"
    if ip.is_multicast:
        return "multicast addresses are not allowed"
    return None


def check_url(url: str) -> Optional[str]:
    """Static check. -> None when acceptable, else a short message that is safe to show to the user."""
    if _allowed_by_env():
        return None
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return "Webhook URL is not valid."
    if not host:
        return "Webhook URL needs a host name."
    if host == "localhost" or host.endswith(".localhost"):
        return "Webhook URL cannot point at localhost."
    ip = _as_ip(host)
    if ip is not None:
        why = _blocked_reason(ip)
        if why:
            return f"Webhook URL not allowed: {why}."
    return None


def check_resolved(url: str) -> Optional[str]:
    """Resolve the host and refuse when ANY address it resolves to is blocked (covers names that point at 127.0.0.1)."""
    static = check_url(url)
    if static or _allowed_by_env():
        return static
    parts = urlsplit(url)
    host = parts.hostname or ""
    if _as_ip(host) is not None:
        return None
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return None   # cannot resolve: the request itself will fail with the real network error
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            continue
        why = _blocked_reason(ip)
        if why:
            return f"Webhook host resolves to a blocked address: {why}."
    return None
