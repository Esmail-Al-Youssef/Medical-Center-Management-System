"""Security helpers for request identity and OTP throttling."""
from __future__ import annotations

import ipaddress

from django.conf import settings


def _normalise_ip(value: str) -> str:
    try:
        return ipaddress.ip_address((value or "").strip()).compressed
    except ValueError:
        return ""


def get_password_reset_client_ip(request) -> str:
    """Return a validated client IP without trusting arbitrary forwarding headers.

    Cloudflare's CF-Connecting-IP is accepted only when the request arrived
    through the dedicated public-origin listener (port 8001 by default) and
    Waitress reports its peer as loopback. That listener is bound exclusively
    to 127.0.0.1 and is the origin configured for the cloudflared process.
    Direct/local listener traffic and non-loopback peers ignore all forwarded
    headers. X-Forwarded-For is intentionally never consulted.
    """
    remote_ip = _normalise_ip(request.META.get("REMOTE_ADDR", ""))
    if not remote_ip:
        return ""

    try:
        remote_is_loopback = ipaddress.ip_address(remote_ip).is_loopback
    except ValueError:
        remote_is_loopback = False

    trusted_port = str(getattr(settings, "CLOUDFLARE_TRUSTED_ORIGIN_PORT", 8001))
    request_port = str(request.META.get("SERVER_PORT", ""))
    if remote_is_loopback and request_port == trusted_port:
        cloudflare_ip = _normalise_ip(request.META.get("HTTP_CF_CONNECTING_IP", ""))
        if cloudflare_ip:
            return cloudflare_ip

    return remote_ip
