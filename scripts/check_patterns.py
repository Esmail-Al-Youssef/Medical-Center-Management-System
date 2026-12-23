#!/usr/bin/env python3
"""Static guard for the error PATTERNS that actually hit this project in real runs.

Each check maps to a past failure (see docs/CHANGELOG.md V4 FIX1..FIX15, V5_FIX1):
  P1  ORM/DB access at import time          -> `manage.py check` on an empty DB crashed (FIX1)
  P2  expected-failure ORM write w/o atomic -> TransactionManagementError in tests (FIX6, FIX14)
  P3  hard-coded Hospital count in tests    -> test DB always has a baseline hospital (V5_FIX1)
  P4  RunPython + schema ops in one migration (Postgres: pending trigger events)
  P5  script encoding/line endings          -> .bat "is not recognized", PowerShell UTF-16 log (FIX1, FIX10)
  P6  template include/extends/static targets that do not exist
  P7  files that must never ship (.env, secrets, caches)
  P8  template uses i18n/static/custom tags without {% load %} (TemplateSyntaxError only at runtime)
Exit code 1 when any error is found. Run: python3 scripts/check_patterns.py
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []
notes: list[str] = []
SKIP_DIRS = {"__pycache__", "venv", ".runtime", "staticfiles", "backups", "node_modules", ".git"}


def py_files():
    for p in ROOT.rglob("*.py"):
        if SKIP_DIRS & set(p.parts):
            continue
        yield p


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


# ---- P1: DB access at import time -------------------------------------------------
def module_level_calls(tree: ast.Module):
    """Yield Call nodes executed at import (not inside def/lambda; class bodies count)."""
    stack = [(n, False) for n in tree.body]
    while stack:
        node, in_func = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Call) and not in_func:
            yield node
        for child in ast.iter_child_nodes(node):
            stack.append((child, in_func))


def attr_chain(node) -> list[str]:
    out = []
    while isinstance(node, ast.Attribute):
        out.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        out.append(node.id)
    elif isinstance(node, ast.Call):
        out.extend(attr_chain(node.func))
    return list(reversed(out))


DB_TRIGGER = {"objects", "multi_hospital", "legacy_compat_enabled"}
for p in py_files():
    if "migrations" in p.parts or p.name.startswith("test") or "tests" in p.parts or p.name in {"manage.py"}:
        continue
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except SyntaxError as e:
        errors.append(f"P0 syntax error {rel(p)}: {e}")
        continue
    for call in module_level_calls(tree):
        chain = attr_chain(call.func)
        # Building a lazy QuerySet (all/filter/none/select_related) does not touch the DB;
        # only terminal methods or multi_hospital() do.
        terminal = {"get", "first", "last", "count", "exists", "create", "get_or_create", "update", "delete",
                    "aggregate", "bulk_create", "update_or_create"}
        if ("objects" in chain and chain[-1] in terminal) or chain[-1:] == ["multi_hospital"]:
            errors.append(f"P1 import-time DB access: {rel(p)}:{call.lineno} {'.'.join(chain)}()")

# ---- P2: assertRaises + ORM write without atomic ----------------------------------
WRITE = re.compile(r"\.(add|update|save|create|delete|set|remove|bulk_create|get_or_create)\(")
for p in py_files():
    if not (p.name.startswith("test") or "tests" in p.parts):
        continue
    src = p.read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        items = [ast.get_source_segment(src, i.context_expr) or "" for i in node.items]
        if not any("assertRaises" in i for i in items):
            continue
        # Only DB-raised errors poison the surrounding transaction; Python-level
        # ValidationError/ValueError/PermissionDenied raised before SQL do not.
        if not any(re.search(r"IntegrityError|DatabaseError|InternalError|ProgrammingError|OperationalError|\bException\b", i) for i in items):
            continue
        if any("atomic" in i for i in items):
            continue
        body = "\n".join(ast.get_source_segment(src, b) or "" for b in node.body)
        if "atomic" in body:
            continue
        if WRITE.search(body) and "client." not in body and "self.client" not in body:
            errors.append(f"P2 assertRaises + ORM write without transaction.atomic: {rel(p)}:{node.lineno}")

# ---- P3: hard-coded hospital count --------------------------------------------------
for p in py_files():
    if not (p.name.startswith("test") or "tests" in p.parts):
        continue
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if re.search(r"assertEqual\(\s*Hospital\.objects\.(all\(\)\.)?count\(\)\s*,\s*\d+", line):
            errors.append(f"P3 literal Hospital count (test DB has a baseline hospital): {rel(p)}:{i}")

# ---- P4: migrations mixing data and schema operations --------------------------------
SCHEMA = {"AddField", "AlterField", "RemoveField", "RenameField", "CreateModel", "DeleteModel", "AddIndex",
          "RemoveIndex", "AddConstraint", "RemoveConstraint", "AlterUniqueTogether", "AlterModelOptions"}
for p in ROOT.glob("*/migrations/[0-9]*.py"):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except SyntaxError as e:
        errors.append(f"P0 syntax error {rel(p)}: {e}")
        continue
    names = [attr_chain(c.func)[-1] for c in ast.walk(tree) if isinstance(c, ast.Call) and isinstance(c.func, (ast.Attribute, ast.Name))]
    data = {"RunPython", "RunSQL"} & set(names)
    schema = SCHEMA & set(names)
    if "RunPython" in data and schema - {"AlterModelOptions"}:
        notes.append(f"P4 (review, already applied in real runs) data+schema mix: {rel(p)} -> {sorted(schema)}")

# ---- P5: scripts encoding / line endings -----------------------------------------------
for p in ROOT.rglob("*"):
    if SKIP_DIRS & set(p.parts) or not p.is_file():
        continue
    if p.suffix == ".bat":
        b = p.read_bytes()
        if b"\n" in b.replace(b"\r\n", b""):
            errors.append(f"P5 .bat must use CRLF only: {rel(p)}")
        if any(c > 127 for c in b):
            errors.append(f"P5 .bat must be ASCII only (cmd 'is not recognized' bug): {rel(p)}")
    elif p.suffix == ".sh":
        if b"\r" in p.read_bytes():
            errors.append(f"P5 .sh must use LF only: {rel(p)}")
    elif p.suffix == ".ps1":
        b = p.read_bytes()
        if any(c > 127 for c in b) and not b.startswith(b"\xef\xbb\xbf"):
            errors.append(f"P5 .ps1 has non-ASCII text without UTF-8 BOM (PowerShell 5.1 misreads it): {rel(p)}")

# ---- P6: template targets ----------------------------------------------------------------
TPL = ROOT / "templates"
STATIC_DIRS = [ROOT / "static"]
for p in TPL.rglob("*.html"):
    src = p.read_text(encoding="utf-8")
    for m in re.finditer(r"{%\s*(?:extends|include)\s+['\"]([^'\"]+)['\"]", src):
        if not (TPL / m.group(1)).exists():
            errors.append(f"P6 missing template '{m.group(1)}' referenced from {rel(p)}")
    for m in re.finditer(r"{%\s*static\s+['\"]([^'\"]+)['\"]", src):
        if not any((d / m.group(1)).exists() for d in STATIC_DIRS):
            errors.append(f"P6 missing static file '{m.group(1)}' referenced from {rel(p)}")

# ---- P8: template tag libraries must be loaded in every template that uses them -----------
I18N = {"trans", "translate", "blocktrans", "blocktranslate", "get_current_language", "get_available_languages",
        "language", "get_language_info"}
LIBS: dict[str, set[str]] = {}
for f in ROOT.glob("*/templatetags/*.py"):
    if f.name != "__init__.py":
        LIBS[f.stem] = set(re.findall(r"@register\.(?:filter|simple_tag|inclusion_tag|tag)(?:\([^)]*\))?\s*\ndef (\w+)", f.read_text(encoding="utf-8")))
for p in TPL.rglob("*.html"):
    src = p.read_text(encoding="utf-8")
    loaded: set[str] = set()
    for m in re.finditer(r"{%\s*load\s+([^%]+)%}", src):
        parts = m.group(1).split()
        loaded |= set(parts[parts.index("from") + 1:] if "from" in parts else parts)
    tags = set(re.findall(r"{%\s*(\w+)", src))
    if tags & I18N and "i18n" not in loaded:
        errors.append(f"P8 uses i18n tags without {{% load i18n %}}: {rel(p)}")
    if "static" in tags and not ({"static", "staticfiles"} & loaded):
        errors.append(f"P8 uses {{% static %}} without {{% load static %}}: {rel(p)}")
    for lib, names in LIBS.items():
        if any(re.search(r"\|\s*" + n + r"\b", src) or n in tags for n in names) and lib not in loaded:
            errors.append(f"P8 uses '{lib}' filters/tags without loading it: {rel(p)}")

# ---- P7: files that must not ship ------------------------------------------------------------
for name in (".env",):
    if (ROOT / name).exists():
        notes.append(f"P7 {name} exists locally (excluded from the zip by the build command)")
secret = re.compile(r"""(?i)(password|secret|token|api_key)\s*=\s*['"][^'"\s]{8,}['"]""")
for p in py_files():
    if p.name.startswith("test") or "tests" in p.parts or "migrations" in p.parts:
        continue
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if secret.search(line) and "os.environ" not in line and "env(" not in line and "get(" not in line:
            notes.append(f"P7 (review) possible hard-coded secret: {rel(p)}:{i}: {line.strip()[:80]}")

for n in notes:
    print("note:", n)
for e in errors:
    print("ERROR:", e)
print(f"check_patterns: errors={len(errors)} notes={len(notes)}")
sys.exit(1 if errors else 0)
