"""Waitress runner with a small local stop-file hook for the PowerShell launcher."""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = PROJECT_ROOT / ".runtime"
WAITRESS_HOST = "127.0.0.1"  # Never bind the public origin to a LAN interface.
WAITRESS_PORT = int(os.environ.get("WAITRESS_PORT", "8001"))
STOP_FILE = Path(os.environ.get(
    "WAITRESS_STOP_FILE", str(RUNTIME_DIR / f"stop_waitress_{WAITRESS_PORT}.request")
))
if WAITRESS_PORT not in (8000, 8001):
    raise RuntimeError("WAITRESS_PORT must be 8000 (local) or 8001 (Cloudflare origin).")

os.chdir(PROJECT_ROOT)
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

print("[waitress] runner process started", flush=True)

import django  # noqa: E402

print("[waitress] initializing Django", flush=True)
django.setup()
print("[waitress] Django initialization completed", flush=True)

from django.core.wsgi import get_wsgi_application  # noqa: E402
from waitress import create_server  # noqa: E402


def main() -> int:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    STOP_FILE.unlink(missing_ok=True)
    print(f"[waitress] creating WSGI server on {WAITRESS_HOST}:{WAITRESS_PORT}", flush=True)
    server = create_server(
        get_wsgi_application(),
        host=WAITRESS_HOST,
        port=WAITRESS_PORT,
        threads=8,
        ident="medical-center-waitress",
    )
    print("[waitress] listener created; entering serve loop", flush=True)
    failure: list[BaseException] = []

    def serve() -> None:
        try:
            server.run()
        except BaseException as exc:  # surfaced to the parent through stderr
            failure.append(exc)

    worker = threading.Thread(target=serve, name="waitress-server", daemon=True)
    worker.start()
    try:
        while worker.is_alive() and not STOP_FILE.exists():
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        worker.join(timeout=10)
        STOP_FILE.unlink(missing_ok=True)

    if worker.is_alive():
        print("Waitress did not stop within 10 seconds.", file=sys.stderr, flush=True)
        return 2
    if failure:
        print(f"Waitress stopped after an internal error: {type(failure[0]).__name__}: {failure[0]}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
