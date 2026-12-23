"""Verify the public HTTPS Quick Tunnel is reachable without bypassing its email gate."""
from __future__ import annotations

import sys
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: probe_public_tunnel.py https://name.trycloudflare.com/", file=sys.stderr)
        return 2
    url = sys.argv[1]
    if not url.startswith("https://") or ".trycloudflare.com" not in url:
        print("refusing non-HTTPS or non-Quick-Tunnel URL", file=sys.stderr)
        return 2
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MedicalCenter-Readiness-Probe/1.0", "Connection": "close"},
        method="GET",
    )
    opener = urllib.request.build_opener(NoRedirect)
    edge_marker = ""
    try:
        with opener.open(request, timeout=12) as response:
            status = response.status
            edge_marker = response.headers.get("CF-Ray", "")
            response.read(2048)
    except urllib.error.HTTPError as exc:
        status = exc.code
        edge_marker = exc.headers.get("CF-Ray", "") if exc.headers else ""
        exc.close()
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"HTTPS {status}; CF-Ray={'present' if edge_marker else 'missing'}")
    # Cloudflare's email challenge may return a redirect or client response.
    # Require a Cloudflare edge marker and reject 5xx, including Error 1033/52x.
    return 0 if 100 <= status < 500 and edge_marker else 1


if __name__ == "__main__":
    raise SystemExit(main())
