"""Screenshot the admin dashboard (both themes, desktop + phone) without Django.

Uses scripts/preview_templates.py (an approximation of Django templates) with sample data built by the
real dashboard.chart_helpers (Django's gettext is stubbed). Needs Playwright + Chromium.

    python scripts/preview_dashboard.py OUT_DIR [--empty]

Writes OUT_DIR/dashboard-{dark,light}-{desktop,mobile}.png. Visual aid only.
"""
from __future__ import annotations

import http.server
import importlib.util
import socketserver
import sys
import threading
import types
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preview_templates as pt  # noqa: E402


def load_chart_helpers():
    for name in ("django", "django.utils", "django.utils.translation"):
        sys.modules.setdefault(name, types.ModuleType(name))
    tr = sys.modules["django.utils.translation"]
    tr.gettext_lazy = tr.gettext = lambda s: s
    spec = importlib.util.spec_from_file_location("ch", ROOT / "dashboard" / "chart_helpers.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sample_context(empty=False):
    ch = load_chart_helpers()
    days = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
    counts = [0] * 7 if empty else [6, 9, 7, 12, 10, 4, 8]
    specialties = [] if empty else [("الباطنية", 22), ("الأطفال", 15), ("العظام", 11), ("الجلدية", 7), ("القلب", 5)]
    user = {"is_authenticated": True, "role": "ADMIN", "username": "admin", "get_full_name": "د. سارة المنصور",
            "last_login": "2026-12-02 08:03", "get_role_display": "مدير النظام"}
    ctx = {
        "LANGUAGE_CODE": "ar", "LANGUAGE_BIDI": True, "user": user, "request": {"user": user, "resolver_match": {"url_name": "home"}},
        "nav_app_name": "dashboard", "dashboard_title": "لوحة مدير النظام", "dashboard_user_name": "د. سارة المنصور",
        "current_role_label": "مدير النظام",
        "total_patients": 0 if empty else 1284, "total_visits": 0 if empty else 3920, "appointments_week": 0 if empty else 56,
        "total_doctors": 18, "total_specialties": 9, "open_referrals": 0 if empty else 14, "overdue_followups": 0 if empty else 5,
        "lab_pending_orders": 0 if empty else 11,
        "patients_change": None if empty else ch.pct_change(120, 104), "visits_change": None if empty else ch.pct_change(310, 340),
        "appointments_change": None if empty else ch.pct_change(56, 56),
        "today_appointments_total": 0 if empty else 24, "today_appointments_completed": 15, "today_appointments_completion": 63,
        "billed_total": 0 if empty else 48250.0, "collected_total": 36100.0, "outstanding_balance": 12150.0,
        "collection_pct": 75, "collection_ring_pct": 75,
        "daily_appointments": ch.build_line_series(list(zip(days, counts))),
        "specialty_segments": ch.build_donut_segments(specialties), "specialty_total": sum(n for _, n in specialties),
        "gender_split": None if empty else ch.gender_split(520, 764),
        "clinic_performance": [] if empty else [
            {"name": "عيادة الباطنية", "total": 40, "completed": 36, "rate": 90},
            {"name": "عيادة الأطفال", "total": 31, "completed": 22, "rate": 71},
            {"name": "عيادة العظام", "total": 18, "completed": 9, "rate": 50}],
        "recent_activities": [] if empty else [
            {"kind": "patient", "text": "تسجيل مريض جديد: أحمد علي", "when": 1},
            {"kind": "appointment", "text": "حجز موعد في عيادة الأطفال", "when": 1},
            {"kind": "visit", "text": "زيارة مكتملة — د. ليلى", "when": 1},
            {"kind": "referral", "text": "تحويل إلى المختبر", "when": 1}],
    }
    return ctx


def role_context(role, empty=False):
    """Sample data for non-admin dashboards (visual aid only)."""
    ch = load_chart_helpers()
    days = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
    series = ch.build_line_series(list(zip(days, [0] * 7 if empty else [3, 5, 4, 7, 6, 2, 5])))
    labels = {"doctor": ("DOCTOR", "طبيب"), "nurse": ("NURSE", "ممرض"), "reception": ("RECEPTIONIST", "موظف استقبال"),
              "accountant": ("ACCOUNTANT", "محاسب"), "followup": ("FOLLOWUP_STAFF", "موظف متابعة"),
              "lab": ("LAB_TECHNICIAN", "فني مختبر"), "patient": ("PATIENT", "مريض")}
    code, label = labels[role]
    ctx = sample_context(empty)
    user = {"is_authenticated": True, "role": code, "username": role, "get_full_name": "سامر الأحمد", "get_role_display": label}
    ctx.update(user=user, request={"user": user, "resolver_match": {"url_name": "home"}}, current_role_label=label,
               dashboard_title="لوحة " + label, dashboard_user_name="سامر الأحمد")
    for k in ("total_patients", "total_visits", "appointments_week", "total_doctors", "total_specialties", "open_referrals",
              "overdue_followups", "lab_pending_orders", "billed_total"):
        ctx[k] = None
    appts = [] if empty else [
        {"date": "2026-12-03", "start_time": "09:30", "patient": {"full_name": "أحمد علي"}, "clinic": {"name": "عيادة الباطنية"},
         "doctor": "د. سارة", "status": "CONFIRMED", "get_status_display": "مؤكد", "visit": None, "patient_id": 1, "pk": 1},
        {"date": "2026-12-03", "start_time": "10:15", "patient": {"full_name": "ليلى حسن"}, "clinic": {"name": "عيادة الأطفال"},
         "doctor": "د. سارة", "status": "SCHEDULED", "get_status_display": "مجدول", "visit": {"pk": 2}, "patient_id": 2, "pk": 2}]
    seg = ch.build_donut_segments([] if empty else [("مكتمل", 14), ("مجدول", 9), ("ملغى", 3)])
    ctx.update(
        role_daily_series=series, role_trend_title="النشاط", role_status_title="حالة المواعيد", role_status_segments=seg,
        role_status_total=0 if empty else 26, role_donut_unit="موعد",
        role_activity_items=[] if empty else [{"text": "زيارة مكتملة للمريض أحمد", "when": "2026-12-02"}, {"text": "موعد جديد", "when": "2026-12-02"}],
        todays_appointments=0 if empty else 8, doctor_total_patients=0 if empty else 142, doctor_pending_followups=0 if empty else 6,
        open_referrals=0 if empty else 4, doctor_completion_rate=0 if empty else 82, upcoming_appointments=appts,
        doctor_daily_appointments=series, recent_visits=[] if empty else [
            {"pk": 5, "patient": {"full_name": "نور خالد"}, "created_at": "2026-12-01 11:20", "diagnosis": "التهاب في الحلق"}],
        patients_today=0 if empty else 11, clinic_count=2, nurse_completion_rate=0 if empty else 76,
        reception_completion_rate=80, reception_week_appointments=0 if empty else 56, total_patients_x=0,
        unpaid_invoices_count=0 if empty else 7, accountant_paid_invoices_count=0 if empty else 31, accountant_collection_rate=75,
        accountant_billed_total=48250, accountant_collected_total=36100, accountant_outstanding_balance=12150,
        followup_completion_rate=68, lab_unverified_results=0 if empty else 3, lab_completion_rate=90)
    if role == "reception":
        ctx.update(total_patients=0 if empty else 1284)
    if role == "followup":
        ctx.update(overdue_followups=0 if empty else 5, todays_followups=0 if empty else 3)
    if role == "lab":
        ctx.update(lab_pending_orders=0 if empty else 11)
    if role == "accountant":
        ctx.update(unpaid_invoices_count=0 if empty else 7)
    return ctx


def serve(port):
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    server = socketserver.TCPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    empty = "--empty" in sys.argv
    role = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--role=")), "admin")
    if role == "admin":
        html = pt.render_template("dashboard/home.html", sample_context(empty), static="/static/")
    else:
        tpl = {"doctor": "dashboard/doctor_home.html", "nurse": "dashboard/nurse_home.html"}.get(role, "dashboard/home.html")
        html = pt.render_template(tpl, role_context(role, empty), static="/static/")
    page_path = ROOT / "_preview_dashboard.html"
    page_path.write_text(html, encoding="utf8")
    server = serve(8765)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for theme in ("dark", "light"):
                for label, size in (("desktop", {"width": int(__import__("os").environ.get("PW", 1440)), "height": 900}), ("mobile", {"width": 390, "height": 844})):
                    ctx = browser.new_context(viewport=size, reduced_motion="reduce")
                    page = ctx.new_page()
                    page.goto("http://127.0.0.1:8765/_preview_dashboard.html")
                    page.evaluate("t => { document.documentElement.dataset.theme = t; try { localStorage.setItem('mc-theme', t); } catch (e) {} }", theme)
                    page.add_style_tag(content="[data-reveal]{opacity:1!important;transform:none!important}")
                    page.wait_for_timeout(500)
                    suffix = ("-empty" if empty else "")
                    name = "dashboard" if role == "admin" else f"dashboard-{role}"
                    page.screenshot(path=str(out / f"{name}-{theme}-{label}{suffix}.png"), full_page=True)
                    ctx.close()
            browser.close()
    finally:
        server.shutdown()
        page_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
