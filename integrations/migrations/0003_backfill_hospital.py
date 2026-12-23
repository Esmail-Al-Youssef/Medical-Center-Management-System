from django.db import migrations


def forwards(apps, schema_editor):
    Hospital = apps.get_model("core", "Hospital")
    hospitals = list(Hospital.objects.all()[:2])
    if len(hospitals) != 1:
        return  # لا نخمّن مستشفى المفتاح عند تعدد المستشفيات
    for name in ("ApiKey", "WebhookEndpoint"):
        apps.get_model("integrations", name).objects.filter(hospital__isnull=True).update(hospital=hospitals[0])


class Migration(migrations.Migration):
    dependencies = [("integrations", "0002_hospital_scope")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
