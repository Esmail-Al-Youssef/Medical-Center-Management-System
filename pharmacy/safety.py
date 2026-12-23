"""فحوص السلامة الدوائية قبل حفظ الوصفة: حساسية، تداخلات، تكرار علاجي.

تنبيهات مساعدة فقط: لا تغني عن الحكم السريري. الطبيب يستطيع تجاوزها بتأكيد صريح يُسجَّل في سجل النشاط.
المطابقة نصية على الاسم التجاري/العلمي (بعد التوحيد)، لذلك يُنصح بتعبئة «الاسم العلمي» لكل دواء.
"""
import re
from dataclasses import dataclass

from django.utils.translation import gettext as _

from .models import DrugInteraction, Prescription

# صنف الحساسية ← مواد تندرج تحته (بالعلمية، إنجليزي صغير) + مرادفات عربية للصنف
ALLERGY_CLASSES = {
    "penicillin": (["penicillin", "amoxicillin", "ampicillin", "cloxacillin", "flucloxacillin", "piperacillin", "amoxicilline"], ["بنسلين", "بنسيلين", "بنيسلين", "أموكسيسيلين", "اموكسيسيلين", "أمبيسيلين"]),
    "sulfa": (["sulfamethoxazole", "sulfadiazine", "sulfasalazine", "co-trimoxazole", "cotrimoxazole", "sulfonamide"], ["سلفا", "سلفوناميد", "سلفونامايد", "بكتريم"]),
    "nsaid": (["aspirin", "acetylsalicylic", "ibuprofen", "diclofenac", "naproxen", "ketorolac", "indomethacin", "piroxicam", "mefenamic"], ["أسبرين", "اسبرين", "مسكنات غير ستيروئيدية", "ايبوبروفين", "إيبوبروفين", "ديكلوفيناك"]),
    "cephalosporin": (["cef", "ceph"], ["سيفالوسبورين", "سيفالوسبورينات", "سيفترياكسون"]),
    "macrolide": (["erythromycin", "azithromycin", "clarithromycin"], ["ماكروليد", "إريثروميسين", "ازيثروميسين", "أزيثروميسين"]),
}
_SPLIT = re.compile(r"[,،;؛\n/|]+")


@dataclass(frozen=True)
class Alert:
    kind: str       # ALLERGY | INTERACTION | DUPLICATE
    severity: str   # MAJOR | MODERATE | MINOR
    message: str


def _norm(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _names(medication):
    return {n for n in (_norm(medication.generic_name), _norm(medication.name)) if n}


def _tokens(text):
    return [t for t in (_norm(p) for p in _SPLIT.split(text or "")) if len(t) >= 3]


def _hits(names, needle):
    return any(needle in n or (len(n) >= 4 and n in needle) for n in names)


def allergy_alerts(patient, medications):
    alerts = []
    tokens = _tokens(getattr(patient, "allergies", ""))
    if not tokens:
        return alerts
    for medication in medications:
        names = _names(medication)
        for token in tokens:
            matched = _hits(names, token)
            if not matched:
                for members, aliases in ALLERGY_CLASSES.values():
                    if (token in members or any(a in token or token in a for a in aliases)) and any(m in n for m in members for n in names):
                        matched = True
                        break
            if matched:
                alerts.append(Alert("ALLERGY", "MAJOR", _("حساسية: المريض مسجَّل لديه «%(allergy)s» والدواء «%(drug)s» قد يسببها.") % {"allergy": token, "drug": medication.name}))
                break
    return alerts


def interaction_alerts(medications, other_medications=()):
    alerts, seen = [], set()
    pool = [(m, True) for m in medications] + [(m, False) for m in other_medications]
    rules = list(DrugInteraction.objects.all())
    for i, (m1, new1) in enumerate(pool):
        for m2, new2 in pool[i + 1:]:
            if not (new1 or new2) or m1.pk == m2.pk:
                continue
            for rule in rules:
                n1, n2 = _names(m1), _names(m2)
                if (_hits(n1, rule.drug_a) and _hits(n2, rule.drug_b)) or (_hits(n1, rule.drug_b) and _hits(n2, rule.drug_a)):
                    key = (frozenset((m1.pk, m2.pk)), rule.pk)
                    if key in seen:
                        continue
                    seen.add(key)
                    where = "" if (new1 and new2) else " " + _("(مع دواء في وصفة مفتوحة سابقة)")
                    alerts.append(Alert("INTERACTION", rule.severity, _("تداخل %(sev)s: %(a)s + %(b)s%(where)s. %(note)s") % {
                        "sev": rule.get_severity_display(), "a": m1.name, "b": m2.name, "where": where, "note": rule.note}))
    return alerts


def duplicate_alerts(medications, open_medications):
    alerts = []
    open_ids = {m.pk: m for m in open_medications}
    for medication in medications:
        if medication.pk in open_ids:
            alerts.append(Alert("DUPLICATE", "MODERATE", _("تكرار علاجي: «%(drug)s» موصوف مسبقاً للمريض في وصفة مفتوحة.") % {"drug": medication.name}))
            continue
        generic = _norm(medication.generic_name)
        if generic and any(_norm(o.generic_name) == generic for o in open_ids.values()):
            alerts.append(Alert("DUPLICATE", "MODERATE", _("تكرار علاجي: مادة «%(g)s» موصوفة مسبقاً بدواء آخر.") % {"g": generic}))
    return alerts


def check_prescription(patient, medications):
    """يعيد قائمة Alert مرتبة بالشدة (الشديد أولاً)."""
    open_meds = []
    for prescription in Prescription.objects.filter(patient=patient, status=Prescription.Status.OPEN).prefetch_related("items__medication"):
        open_meds.extend(item.medication for item in prescription.items.all())
    alerts = allergy_alerts(patient, medications) + interaction_alerts(medications, open_meds) + duplicate_alerts(medications, open_meds)
    order = {"MAJOR": 0, "MODERATE": 1, "MINOR": 2}
    return sorted(alerts, key=lambda a: order.get(a.severity, 3))
