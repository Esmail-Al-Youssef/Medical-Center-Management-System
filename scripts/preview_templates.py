"""Dependency-free approximation of Django's template engine, for VISUAL previews only.

Renders a template (with {% extends %}/{% block %}/{% include %}/{% if %}/{% for %}/{% with %}/{% trans %})
against a sample context so the pages can be screenshotted with Chromium without installing Django.
It is NOT Django: unknown tags render empty, unknown variables are falsy/empty, filters are approximated.
Never use it to judge template logic; use `manage.py test` for that.

    python scripts/preview_templates.py dashboard/home.html out.html [--static /static/]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
TOKEN = re.compile(r"(\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\})", re.S)
KEYWORDS = {"and", "or", "not", "in", "is", "None", "True", "False", "if", "else"}
END = {"if": "endif", "for": "endfor", "with": "endwith", "block": "endblock", "blocktrans": "endblocktrans",
       "blocktranslate": "endblocktranslate", "comment": "endcomment", "verbatim": "endverbatim", "spaceless": "endspaceless"}


class Missing(str):
    """Falsy, attribute-safe placeholder for unknown variables."""
    def __bool__(self):
        return False
    def __getattr__(self, _name):
        return Missing("")
    def __call__(self, *a, **k):
        return Missing("")


MISSING = Missing("")


def lookup(ctx, path):
    cur = ctx
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part, MISSING)
        elif isinstance(cur, (list, tuple)) and part.isdigit():
            cur = cur[int(part)] if int(part) < len(cur) else MISSING
        else:
            cur = getattr(cur, part, MISSING)
        if callable(cur) and not isinstance(cur, (Missing, type)):
            try:
                cur = cur()
            except TypeError:
                pass
    return cur


def parse(text):
    tokens = TOKEN.split(text)
    pos = 0

    def parse_until(stops):
        nonlocal pos
        nodes = []
        while pos < len(tokens):
            tok = tokens[pos]
            pos += 1
            if tok.startswith("{#"):
                continue
            if tok.startswith("{{"):
                nodes.append(("var", tok[2:-2].strip()))
            elif tok.startswith("{%"):
                body = tok[2:-2].strip()
                name = body.split()[0] if body else ""
                if name in stops:
                    return nodes, body
                if name == "verbatim":
                    raw = []
                    while pos < len(tokens) and not tokens[pos].strip("{% ").startswith("endverbatim"):
                        raw.append(tokens[pos]); pos += 1
                    pos += 1
                    nodes.append(("text", "".join(raw)))
                elif name == "if":
                    branches, cond = [], body[2:].strip()
                    while True:
                        inner, stop = parse_until({"elif", "else", "endif"})
                        branches.append((cond, inner))
                        if stop.startswith("elif"):
                            cond = stop[4:].strip()
                        elif stop.startswith("else"):
                            cond = "True"
                        else:
                            break
                    nodes.append(("if", branches))
                elif name == "for":
                    inner, stop = parse_until({"empty", "endfor"})
                    empty = []
                    if stop.startswith("empty"):
                        empty, _ = parse_until({"endfor"})
                    nodes.append(("for", body, inner, empty))
                elif name in ("with", "block", "blocktrans", "blocktranslate", "comment", "spaceless"):
                    stops_ = {END[name], "plural"} if name.startswith("blocktrans") else {END[name]}
                    inner, stop = parse_until(stops_)
                    if stop.startswith("plural"):
                        _plural, _ = parse_until({END[name]})
                    nodes.append((name, body, inner))
                else:
                    nodes.append(("tag", name, body))
            else:
                nodes.append(("text", tok))
        return nodes, ""

    return parse_until(set())[0]


class Renderer:
    def __init__(self, ctx, static="/static/"):
        self.ctx = ctx
        self.static = static
        self.blocks = {}

    # ---- expressions ----
    def value(self, expr, ctx):
        expr = expr.strip()
        parts = self._split_filters(expr)
        base = parts[0].strip()
        if base[:1] in "\"'":
            val = ast.literal_eval(base)
        elif re.fullmatch(r"-?\d+(\.\d+)?", base):
            val = float(base) if "." in base else int(base)
        elif base.startswith("_("):
            val = ast.literal_eval(base[2:-1].strip())
        else:
            val = lookup(ctx, base)
        for flt in parts[1:]:
            name, _, arg = flt.partition(":")
            arg_v = self.value(arg, ctx) if arg else None
            name = name.strip()
            if name == "default":
                val = val if val else arg_v
            elif name == "floatformat":
                try:
                    val = f"{float(val):,.{int(arg_v) if arg_v is not None else 1}f}"
                except (TypeError, ValueError):
                    pass
            elif name == "timesince":
                val = "3 ساعات"
            elif name == "date":
                val = "2026-12-02"
            elif name == "length":
                val = len(val) if hasattr(val, "__len__") else 0
        return val

    @staticmethod
    def _split_filters(expr):
        out, buf, quote = [], "", ""
        for ch in expr:
            if quote:
                buf += ch
                quote = "" if ch == quote else quote
            elif ch in "\"'":
                quote = ch; buf += ch
            elif ch == "|":
                out.append(buf); buf = ""
            else:
                buf += ch
        out.append(buf)
        return out

    def cond(self, expr, ctx):
        py = expr.replace(" is not None", " != None").replace(" is None", " == None")

        def repl(m):
            word = m.group(0)
            return word if word in KEYWORDS else f"V({word!r})"

        py = re.sub(r"(?<![\w.'\"])[A-Za-z_][\w.]*(?![\w'\"(])", repl, re.sub(r"(\"[^\"]*\"|'[^']*')", lambda m: m.group(0), py))
        try:
            return bool(eval(py, {"V": lambda n: lookup(ctx, n)}))
        except Exception:
            return False

    # ---- rendering ----
    def render(self, nodes, ctx):
        out = []
        for node in nodes:
            kind = node[0]
            if kind == "text":
                out.append(node[1])
            elif kind == "var":
                val = self.value(node[1], ctx)
                out.append("" if val is None or isinstance(val, Missing) else str(val))
            elif kind == "if":
                for cond, inner in node[1]:
                    if cond == "True" or self.cond(cond, ctx):
                        out.append(self.render(inner, ctx)); break
            elif kind == "for":
                m = re.match(r"for\s+(.+?)\s+in\s+(.+)", node[1])
                names = [n.strip() for n in m.group(1).split(",")]
                seq = self.value(m.group(2).replace(" reversed", ""), ctx)
                items = list(seq) if seq and not isinstance(seq, (str, Missing)) else []
                if not items:
                    out.append(self.render(node[3], ctx))
                for i, item in enumerate(items):
                    local = dict(ctx)
                    if len(names) == 1:
                        local[names[0]] = item
                    else:
                        for n, v in zip(names, item):
                            local[n] = v
                    local["forloop"] = {"counter": i + 1, "counter0": i, "first": i == 0, "last": i == len(items) - 1}
                    out.append(self.render(node[2], local))
            elif kind == "with":
                local = dict(ctx)
                for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|[\w.|:\"']+)", node[1]):
                    local[k] = self.value(v, ctx)
                out.append(self.render(node[2], local))
            elif kind == "block":
                name = node[1].split()[1]
                out.append(self.render(self.blocks.get(name, node[2]), ctx))
            elif kind in ("blocktrans", "blocktranslate"):
                local = dict(ctx)
                for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|[\w.|:\"']+)", node[1]):
                    local[k] = self.value(v, ctx)
                text = re.sub(r"%\((\w+)\)s", lambda mm: str(local.get(mm.group(1), "")), self.render(node[2], local))
                target = re.search(r"asvar\s+(\w+)", node[1])
                if target:
                    ctx[target.group(1)] = text
                else:
                    out.append(text)
            elif kind == "tag":
                out.append(self.tag(node[1], node[2], ctx))
            elif kind == "comment":
                pass
            else:
                out.append(self.render(node[2], ctx))
        return "".join(out)

    def tag(self, name, body, ctx):
        if name in ("trans", "translate"):
            m = re.match(r"\w+\s+(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')(?:\s+as\s+(\w+))?", body)
            text = ast.literal_eval(m.group(1))
            if m.group(2):
                ctx[m.group(2)] = text
                return ""
            return text
        if name == "static":
            return self.static + ast.literal_eval(body.split(None, 1)[1].strip())
        if name == "url":
            parts = body.split()
            target = "#" + parts[1].strip("'\"")
            if "as" in parts:
                ctx[parts[parts.index("as") + 1]] = target
                return ""
            return target
        if name == "now":
            return "2026-12-02"
        if name == "include":
            m = re.match(r"include\s+(\"[^\"]+\"|'[^']+')(.*)", body)
            tpl = ast.literal_eval(m.group(1))
            rest = m.group(2)
            local = {} if re.search(r"\bonly\b", rest) else dict(ctx)
            for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|[\w.|:\"']+)", rest):
                local[k] = self.value(v, ctx)
            return self.render(parse((TEMPLATES / tpl).read_text(encoding="utf8")), local)
        return ""


def render_template(name, ctx, static="/static/"):
    text = (TEMPLATES / name).read_text(encoding="utf8")
    nodes = parse(text)
    renderer = Renderer(ctx, static)
    parent = None
    for node in nodes:
        if node[0] == "tag" and node[1] == "extends":
            parent = ast.literal_eval(node[2].split(None, 1)[1].strip())
    if parent:
        def collect(ns):
            for n in ns:
                if n[0] == "block":
                    renderer.blocks[n[1].split()[1]] = n[2]
                if n[0] in ("if", ):
                    for _c, inner in n[1]:
                        collect(inner)
        collect(nodes)
        return render_template_with(parent, ctx, renderer)
    return renderer.render(nodes, ctx)


def render_template_with(name, ctx, renderer):
    nodes = parse((TEMPLATES / name).read_text(encoding="utf8"))
    return renderer.render(nodes, ctx)


if __name__ == "__main__":
    print("library module; import render_template and pass a context dict", file=sys.stderr)
