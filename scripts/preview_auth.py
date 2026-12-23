"""معاينة بصرية لصفحة الدخول وصفحات المصادقة بدون Django (تقريب للقوالب؛ لا تُستخدم للحكم على المنطق).

    python scripts/preview_auth.py OUT_DIR [login password-reset ...]

الأحجام: 360x800، 390x844، 768x1024، 1440x900؛ اللغتان العربية/الإنجليزية؛ الوضعان الفاتح/الداكن.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preview_templates as pt  # noqa: E402
from preview_dashboard import serve  # noqa: E402

SIZES = {"360": (360, 800), "390": (390, 844), "768": (768, 1024), "1440": (1440, 900)}
PAGES = {
    "login": "accounts/login.html",
    "login-error": "accounts/login.html",
    "password-reset": "accounts/password_reset_form.html",
    "password-reset-verify": "accounts/password_reset_verify.html",
    "password-reset-new": "accounts/password_reset_new_password.html",
    "two-factor-verify": "accounts/two_factor_verify.html",
    "portal-login": "portal/login.html",
    "portal-activate": "portal/activate.html",
}


def context(name):
    err = {"non_field_errors": ["اسم المستخدم أو كلمة المرور غير صحيحة."], "username": {"value": "dr.salma"}} if name == "login-error" else {"non_field_errors": []}
    return {"form": err, "next": "", "LANGUAGE_CODE": "ar", "user": {"is_authenticated": False}, "request": {"user": {"is_authenticated": False}}}


def main():
    from playwright.sync_api import sync_playwright

    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or list(PAGES)
    server = serve(8769)
    tmp = ROOT / "_preview_auth.html"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for name in names:
                tmp.write_text(pt.render_template(PAGES[name], context(name), static="/static/"), encoding="utf8")
                for lang in ("ar", "en"):
                    for theme in ("light", "dark"):
                        for label, (w, h) in SIZES.items():
                            ctx = browser.new_context(viewport={"width": w, "height": h})
                            ctx.add_init_script(f"try{{localStorage.setItem('medical-center-theme','{theme}');localStorage.setItem('medical-center-lang','{lang}');localStorage.setItem('mc-theme','{theme}')}}catch(e){{}}")
                            page = ctx.new_page()
                            page.goto("http://127.0.0.1:8769/_preview_auth.html")
                            page.evaluate("([t,l]) => { const r=document.documentElement; r.dataset.theme=t; r.lang=l; r.dir=l==='ar'?'rtl':'ltr'; }", [theme, lang])
                            page.add_style_tag(content="[data-reveal]{opacity:1!important;transform:none!important}")
                            page.wait_for_timeout(700)
                            overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
                            if overflow:
                                print(f"OVERFLOW {name} {lang} {theme} {label}")
                            page.screenshot(path=str(out / f"{name}-{lang}-{theme}-{label}.png"), full_page=False)
                            ctx.close()
            browser.close()
    finally:
        server.shutdown()
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
