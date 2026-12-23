"""فحص تباين WCAG 2.2 AA لتوليفات الألوان الأساسية في static/css/mc-tokens.css (لكل وضع). يُرجع 1 عند أي فشل.
يقرأ القيم السداسية (#RRGGBB) فقط؛ التوكنات الشفافة (rgba) لا تُفحص هنا."""
import re
import sys
from pathlib import Path

TOKENS = Path(__file__).resolve().parent.parent / "static" / "css" / "mc-tokens.css"

# (المقدمة، الخلفية، الحد الأدنى، وصف)
PAIRS = [
    ("ink", "page", 4.5, "نص أساسي على الصفحة"), ("ink", "surface", 4.5, "نص أساسي على البطاقة"),
    ("ink", "surface-soft", 4.5, "نص أساسي على سطح ثانوي"), ("muted", "page", 4.5, "نص ثانوي على الصفحة"),
    ("muted", "surface", 4.5, "نص ثانوي على البطاقة"), ("muted", "surface-soft", 4.5, "نص ثانوي على سطح ثانوي"),
    ("teal", "surface", 4.5, "رابط/نص teal على البطاقة"), ("teal", "page", 4.5, "رابط teal على الصفحة"),
    ("cyan", "surface", 4.5, "معلومة على البطاقة"), ("emerald", "surface", 4.5, "نجاح على البطاقة"),
    ("danger", "surface", 4.5, "خطر على البطاقة"), ("mc-warning", "surface", 4.5, "تحذير على البطاقة"),
    ("button-text", "teal-2", 4.5, "نص الزر الأساسي"), ("pos-ink", "pos-bg", 4.5, "شارة إيجابية"),
    ("neg-ink", "neg-bg", 4.5, "شارة سلبية"), ("danger-ink", "danger-soft", 4.5, "تنبيه خطر"),
    ("focus", "surface", 3.0, "حلقة التركيز على البطاقة"), ("focus", "page", 3.0, "حلقة التركيز على الصفحة"),
    ("field-line", "field", 3.0, "حدّ الحقل (مكوّن واجهة)"),
]


def lum(hex_color):
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def theme_block(css, theme):
    m = re.search(r'\[data-theme="%s"\]\s*\{(.*?)\n  \}' % theme, css, re.S)
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})\b", m.group(1))) if m else {}


def main():
    css = TOKENS.read_text(encoding="utf-8")
    failed = 0
    for theme in ("light", "dark"):
        t = theme_block(css, theme)
        for fg, bg, minimum, label in PAIRS:
            if fg not in t or bg not in t:
                print(f"[{theme}] تخطّي (غير سداسي/غير موجود): {fg} / {bg}")
                continue
            r = ratio(t[fg], t[bg])
            ok = r >= minimum
            failed += 0 if ok else 1
            print(f"[{theme}] {'OK ' if ok else 'FAIL'} {r:5.2f} (>= {minimum}) {label}: {t[fg]} على {t[bg]}")
    print(f"failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
