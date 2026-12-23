from django.db import migrations


def check(apps, schema_editor):
    """فحص قبل فرض قيد «لكل مريض مستشفى»: لا تخمين ولا تعديل. إن وُجد مرضى بلا مستشفى تتوقف الهجرة مع تعليمات المصالحة."""
    Patient = apps.get_model("patients", "Patient")
    orphans = list(Patient.objects.filter(hospital__isnull=True).values_list("pk", flat=True)[:50])
    if orphans:
        total = Patient.objects.filter(hospital__isnull=True).count()
        raise RuntimeError(
            f"يوجد {total} مريض بلا مستشفى (أمثلة pk: {orphans[:20]}). لن تُخمَّن ملكيتهم. "
            "راجع: python manage.py hospital_preflight_report (قائمة المصالحة)، وحدّد مستشفاهم صراحةً بقرار بشري، ثم أعد الترحيل."
        )
    from django.db.models import F

    mismatch = Patient.objects.filter(branch__isnull=False).exclude(branch__hospital=F("hospital")).count()
    if mismatch:
        raise RuntimeError(
            f"يوجد {mismatch} مريض فرعه يتبع مستشفى غير مستشفاه. لن يُصحَّح بالتخمين؛ راجع hospital_preflight_report وقرّر بشرياً."
        )


class Migration(migrations.Migration):
    dependencies = [("patients", "0007_backfill_hospital_identity"), ("core", "0015_branch_name_unique_per_hospital")]
    operations = [migrations.RunPython(check, migrations.RunPython.noop)]
