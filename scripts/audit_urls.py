"""Resolve every concrete Django URL pattern without calling view code."""
import os
import sys
from pathlib import Path

# Running ``python scripts/audit_urls.py`` puts ``scripts/`` (not the
# repository root) at sys.path[0]. Add the project root explicitly so the
# ``config`` Django package is importable on Windows and other platforms.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
project_root_text = str(PROJECT_ROOT)
if project_root_text not in sys.path:
    sys.path.insert(0, project_root_text)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
import django

django.setup()
from django.urls import URLPattern, URLResolver, get_resolver, resolve  # noqa: E402


def walk(patterns, prefix=""):
    for item in patterns:
        route = prefix + str(item.pattern)
        if isinstance(item, URLResolver):
            yield from walk(item.url_patterns, route)
        elif isinstance(item, URLPattern):
            yield route, item


checked = 0
skipped_dynamic = 0
errors = []
for route, pattern in walk(get_resolver().url_patterns):
    # Dynamic path converters/regex groups need representative arguments and
    # are exercised by the application's request tests instead.
    if "<" in route or "(?P<" in route or "(?" in route:
        skipped_dynamic += 1
        continue
    try:
        resolve("/" + route.lstrip("/"))
        checked += 1
    except Exception as exc:  # report all route failures together
        errors.append((route, repr(exc)))

print(f"Concrete URL patterns resolved: {checked}")
print(f"Dynamic URL patterns skipped (require arguments): {skipped_dynamic}")
if errors:
    for route, error in errors:
        print(f"URL ERROR {route!r}: {error}", file=sys.stderr)
    sys.exit(1)
print("URL resolver audit passed.")
