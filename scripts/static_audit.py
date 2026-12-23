"""فحوص ساكنة محلية لا تحتاج إلى Django أو اتصال PostgreSQL."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
errors: list[str] = []
# Scan project-owned source only. Runtime/dependency directories (especially the
# local Windows venv created by start.ps1) contain third-party Django code and
# must never be treated as application source or template references.
EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", "venv", ".venv",
    "env", ".env", "node_modules", ".tox", ".nox", ".pytest_cache",
    "build", "dist", "site-packages",
}

def is_project_source(path: Path) -> bool:
    try:
        relative_parts = path.relative_to(ROOT).parts
    except ValueError:
        return False
    return not any(part.lower() in EXCLUDED_DIRS for part in relative_parts[:-1])

python_files = [
    p for p in ROOT.rglob("*.py")
    if is_project_source(p) and p.is_file()
]

for path in python_files:
    try:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError) as exc:
        errors.append(f"خطأ Python في {path.relative_to(ROOT)}: {exc}")

template_refs = 0
for path in python_files:
    source = path.read_text(encoding="utf-8")
    for match in re.finditer(r"template_name\s*=\s*['\"]([^'\"]+\.html)['\"]", source):
        template_refs += 1
        template = ROOT / "templates" / match.group(1)
        if not template.is_file():
            errors.append(f"قالب غير موجود: {path.relative_to(ROOT)} -> {match.group(1)}")

route_names: set[str] = set()
for path in python_files:
    if path.name != "urls.py":
        continue
    route_names.update(re.findall(r"name\s*=\s*['\"]([^'\"]+)['\"]", path.read_text(encoding="utf-8")))

url_refs = 0
for path in (ROOT / "templates").rglob("*.html"):
    source = path.read_text(encoding="utf-8")
    for name in re.findall(r"{%\s*url\s+['\"]([^'\"]+)['\"]", source):
        url_refs += 1
        if name.split(":")[-1] not in route_names:
            errors.append(f"اسم URL غير معروف (تحقق ساكن): {path.relative_to(ROOT)} -> {name}")

required_files = [
    ".env.example", "README.md", "manage.py", "requirements.txt",
    "static/vendor/bootstrap/bootstrap.rtl.min.css",
    "static/vendor/bootstrap/bootstrap.bundle.min.js",
]
for relative in required_files:
    if not (ROOT / relative).is_file():
        errors.append(f"ملف أساسي مفقود: {relative}")

print(f"ملفات Python المفحوصة: {len(python_files)}")
print(f"قوالب HTML: {len(list((ROOT / 'templates').rglob('*.html')))}")
print(f"مراجع القوالب في Views: {template_refs}")
print(f"استدعاءات URL داخل القوالب: {url_refs}")
print(f"أخطاء الفحص الساكن: {len(errors)}")
for error in errors:
    print(f"ERROR: {error}")

sys.exit(1 if errors else 0)
