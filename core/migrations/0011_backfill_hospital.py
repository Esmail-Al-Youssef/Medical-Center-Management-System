import os

from django.db import migrations


def backfill(apps, schema_editor):
    """يربط الفروع التي بلا مستشفى بالمستشفى الصحيح دون أي تخمين.

    - مستشفى واحد بالضبط موجود: تُربط به الفروع اليتيمة (قرار المالك: الفروع الحالية كلها فروع داخلية لمستشفى واحد).
    - لا مستشفى وبيانات يتيمة موجودة: يُنشأ المستشفى فقط إذا زوّد المالك اسمه صراحةً عبر
      MCMS_LEGACY_HOSPITAL_NAME (والمحافظة اختيارياً MCMS_LEGACY_HOSPITAL_GOVERNORATE). لا قيم افتراضية.
    - أكثر من مستشفى: لا يُسند شيء (حالة تسوية تُراجع بتقرير hospital_preflight_report). لا حذف ولا دمج.
    الفروع التي لم تُحسم تُعالَج في الهجرة 0013 (تفشل بتعليمات واضحة بدل التخمين)."""
    Hospital = apps.get_model("core", "Hospital")
    Branch = apps.get_model("core", "Branch")
    orphans = Branch.objects.filter(hospital__isnull=True)
    if not orphans.exists():
        return
    hospitals = list(Hospital.objects.order_by("pk")[:2])
    if len(hospitals) == 1:
        orphans.update(hospital=hospitals[0])
        return
    if len(hospitals) > 1:
        return
    name = (os.environ.get("MCMS_LEGACY_HOSPITAL_NAME") or "").strip()
    if not name:
        return
    governorate = (os.environ.get("MCMS_LEGACY_HOSPITAL_GOVERNORATE") or "").strip()
    hospital = Hospital.objects.create(name=name, governorate=governorate)
    orphans.update(hospital=hospital)


class Migration(migrations.Migration):

    dependencies = [("core", "0010_hospital")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
