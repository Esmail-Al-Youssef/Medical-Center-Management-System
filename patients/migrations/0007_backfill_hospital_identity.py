from django.db import migrations


def forwards(apps, schema_editor):
    Patient = apps.get_model("patients", "Patient")
    Identity = apps.get_model("patients", "PatientIdentity")
    # المستشفى من فرع الملف. ملف بلا فرع/فرعه بلا مستشفى يبقى فارغاً ويُراجع يدوياً (لا تخمين ملكية).
    for patient in Patient.objects.filter(hospital__isnull=True, branch__isnull=False).select_related("branch"):
        if patient.branch.hospital_id:
            Patient.objects.filter(pk=patient.pk).update(hospital_id=patient.branch.hospital_id)
    # هوية لكل ملف دون دمج (لا دمج بالتشابه): الربط بين ملفات مستشفيات مختلفة فعل صريح لاحق.
    for patient in Patient.objects.filter(identity__isnull=True):
        identity = Identity.objects.create(
            full_name=patient.full_name, mother_name=patient.mother_name, birth_date=patient.birth_date,
            gender=patient.gender, national_id=patient.national_id,
        )
        identity.identity_number = f"UID-{identity.pk:08d}"
        identity.save(update_fields=["identity_number"])
        Patient.objects.filter(pk=patient.pk).update(identity_id=identity.pk)


class Migration(migrations.Migration):
    dependencies = [("patients", "0006_identity_and_hospital")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
