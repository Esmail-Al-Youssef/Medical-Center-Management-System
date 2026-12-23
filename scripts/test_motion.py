"""Playwright check of the motion switch on the login page and the dashboard (no Django).

Matrix: data-motion (auto/on/off) x emulated OS reduced-motion (reduce/no-preference) -> expected data-motion-active
and whether CSS animations run. Prints a table; exit 1 on any mismatch.   python scripts/test_motion.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preview_templates as pt  # noqa: E402
from preview_dashboard import sample_context, serve  # noqa: E402

# Motion is ALWAYS on: neither a stored "off" nor the OS reduce-motion preference may disable it.
CASES = [("auto", "no-preference", "1"), ("auto", "reduce", "1"), ("on", "reduce", "1"), ("off", "no-preference", "1"),
         ("off", "reduce", "1")]


PROBE = """
addEventListener('pagereveal', (e) => {
  if (!e.viewTransition) return;
  e.viewTransition.ready.then(() => {
    const anims = document.documentElement.getAnimations({subtree: true}).filter(a => a.effect && a.effect.pseudoElement && a.effect.pseudoElement.indexOf('view-transition') > -1);
    sessionStorage.setItem('mc_vt', JSON.stringify(anims.map(a => [a.effect.pseudoElement, a.effect.getTiming().duration])));
  }).catch(() => {});
});
"""


def navigation_tests(browser, bad):
    """Transition timings: login -> dashboard (VT), logout screen, and the no-VT fallback; clickable during a transition."""
    print("\n--- navigation timings (ms) ---")
    for mode, os_pref in (("auto", "no-preference"), ("auto", "reduce"), ("off", "reduce")):
        context = browser.new_context(reduced_motion=os_pref)
        context.add_init_script(f"try{{localStorage.setItem('medical-center-motion','{mode}')}}catch(e){{}}" + PROBE)
        page = context.new_page()
        expect_on = True
        vt = []
        for _attempt in range(4):  # the first cross-document transition in a fresh browser context is occasionally skipped by Chromium
            page.goto("http://127.0.0.1:8767/_motion_login.html")
            page.evaluate("sessionStorage.removeItem('mc_vt')")
            page.evaluate("document.body.insertAdjacentHTML('beforeend','<a id=go href=_motion_dashboard.html style=position:fixed;top:0;left:0;z-index:99>go</a>')")
            page.click("#go")
            page.wait_for_url("**/_motion_dashboard.html")
            page.wait_for_timeout(1300)
            vt = page.evaluate("JSON.parse(sessionStorage.getItem('mc_vt') || '[]')")
            if vt or not expect_on:
                break
        out = next((d for n, d in vt if "old" in n), None)
        inn = next((d for n, d in vt if "new" in n), None)
        ok = (out is not None and abs(out - 1700) < 80 and abs(inn - 1800) < 80) if expect_on else (out in (0, None) and inn in (0, None))
        print(f"login->dashboard  mode={mode:4} reduce={os_pref:13} old={out} new={inn} {'OK' if ok else 'FAIL'}")
        bad += not ok
        # logout screen: time from click to the POST
        stamps = {}
        page.on("request", lambda r: stamps.setdefault("post", __import__("time").time()) if r.method == "POST" else None)
        t0 = __import__("time").time()
        page.evaluate("document.querySelector('form[data-logout] button').click()")
        page.wait_for_timeout(3000)
        elapsed = (stamps.get("post", t0) - t0) * 1000 if "post" in stamps else None
        want_ms = 2200 if expect_on else 0
        ok2 = elapsed is not None and (abs(elapsed - want_ms) < 250 if expect_on else elapsed < 250)
        print(f"logout            mode={mode:4} reduce={os_pref:13} post after {elapsed and round(elapsed)}ms (expected ~{want_ms}) {'OK' if ok2 else 'FAIL'}")
        bad += not ok2
        context.close()
    # fallback (no View Transitions API): link click is delayed by page-out only
    context = browser.new_context(reduced_motion="no-preference")
    context.add_init_script("delete window.CSSViewTransitionRule; try{localStorage.setItem('medical-center-motion','auto')}catch(e){}")
    page = context.new_page()
    page.goto("http://127.0.0.1:8767/_motion_login.html")
    page.evaluate("document.body.insertAdjacentHTML('beforeend','<a id=go href=_motion_dashboard.html>go</a>')")
    import time
    t0 = time.time()
    page.evaluate("document.getElementById('go').click()")
    page.wait_for_url("**/_motion_dashboard.html")
    delay = (time.time() - t0) * 1000
    ok3 = delay < 2200  # with View Transitions the click is not delayed; the JS fallback delays by page-out (~.95s); never beyond the safety limit
    print(f"fallback link     page-out delay {round(delay)}ms (< 2200 safety limit) {'OK' if ok3 else 'FAIL'}")
    bad += not ok3
    context.close()
    return bad


def main() -> int:
    from playwright.sync_api import sync_playwright
    ctx = sample_context()
    ctx["request"] = {"user": ctx["user"], "GET": {}, "resolver_match": {"url_name": "x"}}
    pages = {"login": pt.render_template("accounts/login.html", {"form": {"non_field_errors": []}, "LANGUAGE_CODE": "ar"}),
             "dashboard": pt.render_template("dashboard/home.html", ctx)}
    out = {}
    for name, html in pages.items():
        (ROOT / f"_motion_{name}.html").write_text(html, encoding="utf8")
    server = serve(8767)
    bad = 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            print(f"{'page':10} {'mode':5} {'OS reduce':14} {'active':6} {'anims@300ms':11} result")
            for name in pages:
                for mode, os_pref, expect in CASES:
                    context = browser.new_context(reduced_motion=os_pref)
                    context.add_init_script(f"try{{localStorage.setItem('medical-center-motion','{mode}')}}catch(e){{}}")
                    page = context.new_page()
                    page.goto(f"http://127.0.0.1:8767/_motion_{name}.html")
                    page.wait_for_timeout(300)
                    active = page.evaluate("document.documentElement.dataset.motionActive")
                    running = page.evaluate("document.getAnimations().filter(a => a.playState === 'running').length")
                    ok = active == expect and ((running > 0) if expect == "1" else (running == 0))
                    bad += not ok
                    print(f"{name:10} {mode:5} {os_pref:14} {active:6} {running:<11} {'OK' if ok else 'FAIL'}")
                    context.close()
            bad = navigation_tests(browser, bad)
            browser.close()
    finally:
        server.shutdown()
        for name in pages:
            (ROOT / f"_motion_{name}.html").unlink(missing_ok=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
