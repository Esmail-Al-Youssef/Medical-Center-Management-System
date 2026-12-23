"""Screenshot module pages (forms, lists, details) in both themes, RTL/LTR and phone width, without Django.

Uses scripts/preview_templates.py with small sample objects (Field mimics a bound Django form field).
Visual aid only; template LOGIC must be validated with `manage.py test`.

    python scripts/preview_pages.py OUT_DIR [page ...]       # default: all registered pages
Pages are registered in PAGES below as name -> (template, context factory).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import preview_templates as pt  # noqa: E402
from preview_dashboard import sample_context, serve  # noqa: E402


class Field:
    """Minimal stand-in for a Django BoundField."""

    def __init__(self, name, label, kind="text", value="", required=True, errors=(), choices=(), help_text="", queryset=True):
        self.html_name = self.auto_id = self.id_for_label = f"id_{name}"
        self.name, self.label, self.kind, self.value = name, label, kind, value
        self.errors = list(errors)
        self.help_text = help_text
        self.field = {"required": required, "queryset": {"exists": queryset}}
        self.choices = choices

    def __iter__(self):
        for i, (val, text, checked) in enumerate(self.choices):
            tag = f'<input type="checkbox" name="{self.name}" value="{val}" id="id_{self.name}_{i}"{" checked" if checked else ""}>'
            yield {"tag": tag, "choice_label": text, "id_for_label": f"id_{self.name}_{i}"}

    def __bool__(self):
        return True

    def __str__(self):
        n = self.name
        if self.kind == "select":
            opts = "".join(f'<option>{c}</option>' for c in (self.choices or ["---------"]))
            return f'<select name="{n}" id="id_{n}" class="form-select">{opts}</select>'
        if self.kind == "textarea":
            return f'<textarea name="{n}" id="id_{n}" class="form-control" rows="3">{self.value}</textarea>'
        if self.kind == "check":
            return f'<input type="checkbox" name="{n}" id="id_{n}" class="form-check-input">'
        return f'<input type="{ "number" if self.kind == "number" else "text"}" name="{n}" id="id_{n}" class="form-control" value="{self.value}">'


def base_ctx():
    ctx = sample_context()
    ctx["request"] = {"user": ctx["user"], "GET": {}, "resolver_match": {"url_name": "x"}}
    return ctx


def doctor_form(empty=False, error=False):
    c = base_ctx()
    specs = [] if empty else [("1", "الباطنية", True), ("2", "الأطفال", False), ("3", "العظام", False), ("4", "الجلدية", True), ("5", "القلب", False)]
    clin = [] if empty else [("1", "عيادة الباطنية", False), ("2", "عيادة الأطفال", True)]
    c["form"] = {
        "non_field_errors": [],
        "user": Field("user", "حساب الطبيب", "select", choices=["د. ليلى حسن"]),
        "specialties": Field("specialties", "التخصصات", choices=specs, queryset=not empty,
                             errors=["يجب اختيار تخصص واحد على الأقل للطبيب."] if error else ()),
        "clinics": Field("clinics", "العيادات", required=False, choices=clin, queryset=not empty),
        "license_number": Field("license_number", "رقم الترخيص", value="MD-4821"),
        "default_appointment_duration_minutes": Field("default_appointment_duration_minutes", "مدة الموعد الافتراضية (بالدقائق)", "number", value="20"),
    }
    return c


def doctor_list(empty=False):
    c = base_ctx()
    c["doctors"] = [] if empty else [
        {"license_number": "MD-4821", "specialties": {"all": [{"name": "الباطنية"}, {"name": "القلب"}]}, "clinics": {"all": [{"name": "عيادة الباطنية"}]}, "pk": 1, "__str__": "د. ليلى حسن"},
        {"license_number": "MD-5530", "specialties": {"all": [{"name": "الأطفال"}]}, "clinics": {"all": []}, "pk": 2, "__str__": "د. عمر ناصر"}]
    return c


class FormMock(list):
    """Iterable form: yields Fields; also exposes named fields and non_field_errors."""

    def __init__(self, fields, non_field_errors=()):
        super().__init__(fields)
        self.non_field_errors = list(non_field_errors)
        for f in fields:
            setattr(self, f.name, f)


def patients_list(empty=False, query=""):
    c = base_ctx()
    c["request"]["GET"] = {"q": query}
    rows = [] if empty else [
        {"pk": 1, "medical_number": "MC-000124", "full_name": "أحمد علي الحسن", "birth_date": "1988-04-12", "phone": "+966501234567"},
        {"pk": 2, "medical_number": "MC-000125", "full_name": "نور محمد القاسم", "birth_date": "1995-09-30", "phone": "+966507654321"},
        {"pk": 3, "medical_number": "MC-000126", "full_name": "خالد سعيد المطيري", "birth_date": "1972-01-05", "phone": "+966555001122"}]
    c["patients"] = rows
    c["page_obj"] = {"paginator": {"count": len(rows), "num_pages": 3}, "number": 1, "has_next": True, "has_previous": False, "next_page_number": 2}
    c["is_paginated"] = not empty
    return c


def patient_form(error=False, duplicates=False):
    c = base_ctx()
    c["form"] = FormMock([
        Field("full_name", "الاسم الكامل", value="أحمد علي الحسن", errors=["هذا الحقل مطلوب."] if error else ()),
        Field("birth_date", "تاريخ الميلاد", value="1988-04-12"),
        Field("gender", "الجنس", "select", choices=["ذكر", "أنثى"]),
        Field("phone", "رقم الهاتف", value="+966501234567"),
        Field("address", "العنوان", "textarea", required=False),
        Field("emergency_contact_name", "اسم جهة اتصال الطوارئ", required=False),
        Field("emergency_contact_phone", "هاتف جهة اتصال الطوارئ", required=False)])
    if duplicates:
        c["possible_duplicates"] = [{"pk": 9, "full_name": "أحمد علي الحسن", "medical_number": "MC-000090"}]
    return c


def patient_detail(emergency=True):
    c = base_ctx()
    c["patient"] = {"pk": 1, "full_name": "أحمد علي الحسن", "medical_number": "MC-000124", "birth_date": "1988-04-12", "get_gender_display": "ذكر",
                    "phone": "+966501234567", "address": "الرياض، حي النخيل", "emergency_contact_name": "سارة الحسن" if emergency else "",
                    "emergency_contact_phone": "+966509998877"}
    return c


def appointments_list(empty=False):
    c = base_ctx()
    c["active_filter"] = "week"
    rows = [] if empty else [
        {"pk": i, "patient": {"full_name": n}, "doctor": "د. ليلى حسن", "date": "2026-12-03", "start_time": "09:00", "end_time": "09:30",
         "status": s, "get_status_display": d, "patient_id": i, "visit": None}
        for i, (n, s, d) in enumerate([("أحمد علي الحسن", "SCHEDULED", "مجدول"), ("نور محمد القاسم", "CONFIRMED", "مؤكد"),
                                       ("خالد سعيد", "CANCELLED", "ملغى"), ("منى يوسف", "COMPLETED", "مكتمل"), ("فهد ناصر", "NO_SHOW", "لم يحضر")], 1)]
    c["appointments"] = rows
    c["page_obj"] = {"start_index": 1, "paginator": {"count": len(rows), "num_pages": 2}, "number": 1, "has_next": True, "has_previous": False, "next_page_number": 2}
    c["is_paginated"] = not empty
    return c


def appointment_form(error=False):
    c = base_ctx()
    c["form"] = FormMock([
        Field("patient", "المريض", "select", choices=["أحمد علي الحسن"]), Field("doctor", "الطبيب", "select", choices=["د. ليلى حسن"]),
        Field("clinic", "العيادة", "select", choices=["عيادة الباطنية"]), Field("date", "التاريخ", value="2026-12-03",
              errors=["لا يمكن الحجز في تاريخ سابق."] if error else ()), Field("start_time", "وقت البداية", value="09:00"),
        Field("end_time", "وقت النهاية", value="09:30"), Field("notes", "ملاحظات", "textarea", required=False)],
        non_field_errors=["هذا الوقت محجوز مسبقاً لنفس الطبيب."] if error else ())
    return c


def appointment_cancel():
    c = base_ctx()
    c["object"] = {"patient": {"full_name": "أحمد علي الحسن"}, "doctor": "د. ليلى حسن", "date": "2026-12-03", "start_time": "09:00"}
    c["form"] = FormMock([Field("cancel_reason", "سبب الإلغاء", "textarea", errors=["هذا الحقل مطلوب."])])
    return c


def queue(empty=False):
    c = base_ctx()
    c["checkins"] = [] if empty else [
        {"pk": 1, "patient": {"full_name": "أحمد علي الحسن", "medical_number": "MC-000124"}, "arrived_at": "08:40 - 2026-12-02", "priority": "EMERGENCY",
         "chief_complaint": "ألم صدر حاد", "status": "WAITING", "get_status_display": "في الانتظار", "triage_notes": ""},
        {"pk": 2, "patient": {"full_name": "نور محمد القاسم", "medical_number": "MC-000125"}, "arrived_at": "08:55 - 2026-12-02", "priority": "URGENT",
         "chief_complaint": "حرارة مرتفعة", "status": "TRIAGED", "get_status_display": "تم الفرز", "triage_notes": ""},
        {"pk": 3, "patient": {"full_name": "خالد سعيد", "medical_number": "MC-000126"}, "arrived_at": "09:10 - 2026-12-02", "priority": "ROUTINE",
         "chief_complaint": "متابعة دورية", "status": "IN_CONSULTATION", "get_status_display": "قيد المعاينة", "triage_notes": ""}]
    return c


def checkin_form():
    c = base_ctx()
    c["form"] = FormMock([Field("patient", "المريض", "select", choices=["أحمد علي الحسن"]), Field("priority", "الأولوية", "select", choices=["عادي"]),
                          Field("chief_complaint", "سبب المراجعة", "textarea", errors=["هذا الحقل مطلوب."])])
    return c


VISIT = {"pk": 7, "doctor": "د. ليلى حسن", "created_at": "2026-12-02 09:15", "chief_complaint": "صداع متكرر منذ ثلاثة أيام", "patient": {"pk": 1, "full_name": "أحمد علي الحسن", "medical_number": "MC-000124"},
         "blood_pressure_systolic": 128, "blood_pressure_diastolic": 82, "heart_rate": 76, "temperature_celsius": 37.2,
         "diagnosis": "صداع توتري", "treatment_plan": "راحة وسوائل ومتابعة بعد أسبوع", "prescription": "باراسيتامول 500 مجم عند اللزوم",
         "vital_signs_records": {"all": [{"created_at": "2026-12-02 09:05", "recorded_by": {"get_full_name": "الممرضة هالة"}, "blood_pressure_systolic": 130,
                                        "blood_pressure_diastolic": 85, "heart_rate": 80, "temperature_celsius": 37.0, "oxygen_saturation": 98, "weight_kg": 78, "note": "المريض هادئ"}]}}


def visit_list(empty=False):
    c = base_ctx()
    c["patient"] = VISIT["patient"]
    c["visits"] = [] if empty else [VISIT, dict(VISIT, pk=8, chief_complaint="متابعة ضغط الدم")]
    return c


def visit_form():
    c = base_ctx()
    c["patient"] = VISIT["patient"]
    names = [("chief_complaint", "الشكوى الرئيسية", "textarea"), ("relevant_history", "التاريخ المرضي", "textarea"), ("examination", "الفحص", "textarea"),
             ("blood_pressure_systolic", "الضغط الانقباضي", "number"), ("blood_pressure_diastolic", "الضغط الانبساطي", "number"), ("heart_rate", "النبض", "number"),
             ("temperature_celsius", "الحرارة", "number"), ("weight_kg", "الوزن", "number"), ("height_cm", "الطول", "number"),
             ("diagnosis", "التشخيص", "textarea"), ("treatment_plan", "الخطة العلاجية", "textarea"), ("prescription", "الوصفة", "textarea"), ("notes", "ملاحظات", "textarea")]
    c["form"] = FormMock([Field(n, l, k, required=(n in ("chief_complaint", "diagnosis")), errors=["هذا الحقل مطلوب."] if n == "diagnosis" else ()) for n, l, k in names])
    return c


def visit_detail():
    c = base_ctx()
    c["visit"] = VISIT
    return c


def vitals_form():
    c = base_ctx()
    c["visit"] = VISIT
    c["form"] = FormMock([Field("blood_pressure_systolic", "الضغط الانقباضي", "number"), Field("heart_rate", "النبض", "number"), Field("note", "ملاحظة", "textarea", required=False)])
    return c


def invoice_list(empty=False):
    c = base_ctx()
    c["invoices"] = [] if empty else [
        {"pk": 1, "patient": {"full_name": "أحمد علي الحسن"}, "total_amount": "450.00", "total_paid": "200.00", "balance_due": "250.00", "status": "PARTIALLY_PAID", "get_status_display": "مدفوعة جزئياً"},
        {"pk": 2, "patient": {"full_name": "نور محمد القاسم"}, "total_amount": "120.00", "total_paid": "120.00", "balance_due": "0.00", "status": "PAID", "get_status_display": "مدفوعة بالكامل"}]
    return c


def expense_form():
    c = base_ctx()
    c["expected_balance"] = "1,250.00"
    c["session"] = {"pk": 1}
    c["form"] = FormMock([Field("amount", "المبلغ", "number", errors=["المبلغ يتجاوز الرصيد المتاح."]), Field("reason", "السبب", "textarea")])
    return c


def notifications(empty=False):
    c = base_ctx()
    c["notifications"] = [] if empty else [
        {"pk": 1, "is_read": False, "get_notification_type_display": "تحويل جديد", "created_at": "2026-12-03 08:10", "message": "تم تحويل المريض أحمد علي إلى العيادة الباطنية."},
        {"pk": 2, "is_read": True, "get_notification_type_display": "نتيجة مخبرية", "created_at": "2026-12-02 15:30", "message": "اكتملت نتائج الطلب رقم 18."}]
    c["is_paginated"] = False
    return c


def followups(empty=False):
    c = base_ctx()
    c["request"]["GET"] = {}
    c["followups"] = [] if empty else [
        {"pk": 1, "patient": {"full_name": "أحمد علي الحسن"}, "scheduled_date": "2026-12-01", "is_overdue": True, "status": "PENDING", "get_status_display": "قيد الانتظار"},
        {"pk": 2, "patient": {"full_name": "نور محمد"}, "scheduled_date": "2026-12-09", "is_overdue": False, "status": "PENDING", "get_status_display": "قيد الانتظار"}]
    return c


def lab_detail():
    c = base_ctx()
    c["order"] = {"pk": 18, "patient": {"full_name": "أحمد علي الحسن", "medical_number": "MC-000124"}, "ordered_by": "د. ليلى حسن", "get_priority_display": "عادي",
                  "get_status_display": "قيد التحليل", "created_at": "2026-12-02 09:00", "clinical_notes": "اشتباه فقر دم", "status": "ORDERED", "collected_at": "",
                  "items": {"all": [{"pk": 1, "status": "RESULTED", "get_status_display": "تم إدخال النتيجة", "result_value": "11.2", "unit_snapshot": "g/dL", "reference_range_snapshot": "12-16",
                                      "test": {"name": "هيموغلوبين", "code": "HGB", "specimen": "دم"}},
                                     {"pk": 2, "status": "PENDING", "get_status_display": "بانتظار النتيجة", "result_value": "", "unit_snapshot": "", "reference_range_snapshot": "",
                                      "test": {"name": "سكر صائم", "code": "FBS", "specimen": "دم"}}]}}
    return c


PAGES = {
    "doctor-form": ("departments/doctor_form.html", doctor_form),
    "doctor-form-empty": ("departments/doctor_form.html", lambda: doctor_form(empty=True)),
    "doctor-form-error": ("departments/doctor_form.html", lambda: doctor_form(error=True)),
    "doctor-list": ("departments/doctor_list.html", doctor_list),
    "patients-list": ("patients/patient_list.html", patients_list),
    "patients-list-empty": ("patients/patient_list.html", lambda: patients_list(empty=True, query="")),
    "patients-list-noresult": ("patients/patient_list.html", lambda: patients_list(empty=True, query="xyz")),
    "patient-form": ("patients/patient_form.html", patient_form),
    "patient-form-error": ("patients/patient_form.html", lambda: patient_form(error=True, duplicates=True)),
    "patient-detail": ("patients/patient_detail.html", patient_detail),
    "patient-detail-noemergency": ("patients/patient_detail.html", lambda: patient_detail(emergency=False)),
    "appointments-list": ("appointments/appointment_list.html", appointments_list),
    "appointments-list-empty": ("appointments/appointment_list.html", lambda: appointments_list(empty=True)),
    "appointment-form-error": ("appointments/appointment_form.html", lambda: appointment_form(error=True)),
    "appointment-cancel": ("appointments/appointment_cancel.html", appointment_cancel),
    "queue": ("reception/queue.html", queue),
    "queue-empty": ("reception/queue.html", lambda: queue(empty=True)),
    "checkin-form": ("reception/checkin_form.html", checkin_form),
    "visit-list": ("medical_records/visit_list.html", visit_list),
    "visit-list-empty": ("medical_records/visit_list.html", lambda: visit_list(empty=True)),
    "visit-form": ("medical_records/visit_form.html", visit_form),
    "visit-detail": ("medical_records/visit_detail.html", visit_detail),
    "vitals-form": ("medical_records/vital_signs_form.html", vitals_form),
    "invoice-list": ("billing/invoice_list.html", invoice_list),
    "invoice-list-empty": ("billing/invoice_list.html", lambda: invoice_list(empty=True)),
    "expense-form": ("accounting/expense_form.html", expense_form),
    "notifications": ("notifications/notification_list.html", notifications),
    "notifications-empty": ("notifications/notification_list.html", lambda: notifications(empty=True)),
    "followups": ("followups/followup_list.html", followups),
    "lab-detail": ("laboratory/order_detail.html", lab_detail),
    "doctor-list-empty": ("departments/doctor_list.html", lambda: doctor_list(empty=True)),
}


class Dummy(str):
    """Placeholder value: truthy, any attribute/call/iteration yields more placeholders (layout smoke tests only)."""

    def __new__(cls):
        return super().__new__(cls, "نموذج")

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Dummy()

    def __call__(self, *a, **k):
        return Dummy()

    def __iter__(self):
        return iter([Dummy(), Dummy()])

    def __bool__(self):
        return True


class GenericCtx(dict):
    def get(self, key, default=None):
        if key in self:
            return super().get(key)
        plural = key.endswith("s") or key.endswith("list") or key in ("items", "events", "batches")
        return [Dummy(), Dummy(), Dummy()] if plural else Dummy()


def generic(template):
    base = base_ctx()
    ctx = GenericCtx(base)
    ctx["is_paginated"] = False
    return ctx


GENERIC = ["billing/invoice_detail.html", "billing/payment_form.html", "billing/payment_void_form.html", "accounting/session_detail.html",
           "accounting/session_list.html", "accounting/session_open_form.html", "accounting/session_close_form.html", "accounting/supplier_bill_detail.html",
           "accounting/supplier_bill_list.html", "accounting/supplier_settlement_form.html", "pharmacy/medication_list.html", "pharmacy/medication_pricing_list.html",
           "pharmacy/prescription_list.html", "pharmacy/purchase_order_list.html", "pharmacy/stock_receive_form.html", "pharmacy/dashboard.html",
           "billing/financial_report.html", "followups/patient_journey.html"]
for _tpl in GENERIC:
    PAGES["g-" + _tpl.split("/")[0] + "-" + _tpl.split("/")[1][:-5].replace("_", "-")] = (_tpl, (lambda tp=_tpl: generic(tp)))


def main():
    from playwright.sync_api import sync_playwright
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or list(PAGES)
    server = serve(8766)
    tmp = ROOT / "_preview_page.html"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for name in names:
                template, factory = PAGES[name]
                tmp.write_text(pt.render_template(template, factory(), static="/static/"), encoding="utf8")
                for theme in ("dark", "light"):
                    for label, size in (("desktop", {"width": 1280, "height": 800}), ("mobile", {"width": 390, "height": 844})):
                        page = browser.new_context(viewport=size, reduced_motion="reduce").new_page()
                        page.goto("http://127.0.0.1:8766/_preview_page.html")
                        page.evaluate("t => { document.documentElement.dataset.theme = t; }", theme)
                        page.add_style_tag(content="[data-reveal]{opacity:1!important;transform:none!important}")
                        page.wait_for_timeout(350)
                        overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                        if overflow and label == "mobile":
                            print(f"WARNING horizontal overflow: {name} {theme} {label}")
                        page.screenshot(path=str(out / f"{name}-{theme}-{label}.png"), full_page=True)
            browser.close()
    finally:
        server.shutdown()
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
