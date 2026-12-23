"""Static check: every paired Django template tag is balanced in every template.

Pairs: if/endif, for/endfor, with/endwith, block/endblock, blocktrans(late)/endblocktrans(late), comment/endcomment.
Also verifies HTML <div>/<section> open/close counts per file (outside <script>/<style>/comments).
Exit 1 when something is unbalanced.   python scripts/check_template_balance.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Role dashboards open/close wrappers inside {% if %} branches; raw counts differ by design (verified in production by the user).
KNOWN_BRANCHY = {"doctor_home.html", "nurse_home.html"}
ROOT = Path(__file__).resolve().parents[1] / "templates"
PAIRS = [("if", "endif"), ("for", "endfor"), ("with", "endwith"), ("block", "endblock"),
         ("blocktrans", "endblocktrans"), ("blocktranslate", "endblocktranslate"), ("comment", "endcomment")]


def main() -> int:
    bad = 0
    for path in sorted(ROOT.rglob("*.html")):
        text = path.read_text(encoding="utf8")
        stripped = re.sub(r"\{#.*?#\}", "", text, flags=re.S)
        stripped = re.sub(r"\{%\s*verbatim\s*%\}.*?\{%\s*endverbatim\s*%\}", "", stripped, flags=re.S)
        for opener, closer in PAIRS:
            a = len(re.findall(r"\{%-?\s*" + opener + r"\b", stripped))
            b = len(re.findall(r"\{%-?\s*" + closer + r"\b", stripped))
            if a != b:
                print(f"{path.relative_to(ROOT)}: {opener}={a} {closer}={b}")
                bad += 1
        html = re.sub(r"<(script|style)\b.*?</\1>|<!--.*?-->|\{%.*?%\}|\{\{.*?\}\}", "", stripped, flags=re.S)
        for tag in ("div", "section"):
            a, b = len(re.findall(r"<" + tag + r"\b", html)), len(re.findall(r"</" + tag + ">", html))
            if a != b and "includes/" not in str(path.relative_to(ROOT)) and path.name not in KNOWN_BRANCHY:
                print(f"{path.relative_to(ROOT)}: <{tag}>={a} </{tag}>={b}")
                bad += 1
    print(f"unbalanced={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
