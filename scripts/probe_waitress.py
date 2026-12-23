"""Reliable local HTTP readiness probe for the Waitress/Django origin."""
import http.client
import os

def main() -> int:
    port = int(os.environ.get("PROBE_PORT", "8001"))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/", headers={"X-Forwarded-Proto": "https", "Connection": "close"})
        response = conn.getresponse()
        status = response.status
        response.read(1024)
        print(f"HTTP {status}")
        # Redirects and client errors still prove that Django answered.
        return 0 if 100 <= status < 500 else 2
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()

if __name__ == "__main__":
    raise SystemExit(main())
