"""Report Arabic UI strings used in code/templates that have no entry in locale/en django.po.

Static, dependency-free (no Django, no gettext). Usage:
    python scripts/check_po_coverage.py            # whole project
    python scripts/check_po_coverage.py accounts   # limit to paths containing 'accounts'
Exit status 1 when missing strings are found (only for the selected scope).
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PO = ROOT / "locale" / "en" / "LC_MESSAGES" / "django.po"
ARABIC = re.compile(r"[\u0600-\u06FF]")
FUNCS = {"_", "gettext", "gettext_lazy", "ngettext", "pgettext"}
TRANS_TAG = re.compile(r"""\{%\s*trans\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""")
TRANS_FILTER = re.compile(r"""_\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')\s*\)""")
BLOCKTRANS = re.compile(r"\{%\s*blocktrans(?:late)?\b[^%]*%\}(.*?)\{%\s*endblocktrans(?:late)?\s*%\}", re.S)
VAR = re.compile(r"\{\{\s*([A-Za-z_][\w.]*)\s*\}\}")


def po_msgids() -> set[str]:
    ids, current, in_id = set(), [], False
    for raw in PO.read_text(encoding="utf8").splitlines():
        line = raw.strip()
        if line.startswith("msgid "):
            if in_id:
                ids.add("".join(current))
            current, in_id = [ast.literal_eval(line[6:])], True
        elif line.startswith("msgstr"):
            if in_id:
                ids.add("".join(current))
            in_id = False
        elif in_id and line.startswith('"'):
            current.append(ast.literal_eval(line))
    return {i for i in ids if i}


def py_strings(path: Path):
    try:
        tree = ast.parse(path.read_text(encoding="utf8"))
    except SyntaxError:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            arg = node.args[0]
            if name in FUNCS and isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                yield arg.value


def template_strings(path: Path):
    text = path.read_text(encoding="utf8")
    for match in TRANS_TAG.finditer(text):
        yield (match.group(1) or match.group(2) or "").replace('\\"', '"').replace("\\'", "'")
    for match in TRANS_FILTER.finditer(text):
        yield (match.group(1) or match.group(2) or "").replace('\\"', '"').replace("\\'", "'")
    for match in BLOCKTRANS.finditer(text):
        body = match.group(1)
        if "{% plural %}" in body:
            body = body.split("{% plural %}")[0]
        yield VAR.sub(lambda m: "%(" + m.group(1) + ")s", body).strip()


def main() -> int:
    scope = sys.argv[1] if len(sys.argv) > 1 else ""
    known = po_msgids()
    missing: dict[str, str] = {}
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT).as_posix()
        if not path.is_file() or "/migrations/" in rel or rel.startswith(("venv/", ".venv/", "staticfiles/")):
            continue
        if scope and scope not in rel:
            continue
        if path.suffix == ".py":
            found = py_strings(path)
        elif path.suffix in {".html", ".txt"} and rel.startswith("templates/"):
            found = template_strings(path)
        else:
            continue
        for text in found:
            if text and ARABIC.search(text) and text not in known:
                missing.setdefault(text, rel)
    for text, rel in sorted(missing.items(), key=lambda item: item[1]):
        print(f"{rel}: {text}")
    print(f"missing={len(missing)}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
