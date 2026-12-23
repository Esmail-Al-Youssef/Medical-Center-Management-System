from django.db import migrations


def deactivate(apps, schema_editor):
    """مفاتيح/نقاط Webhook بلا مستشفى لم تكن تصل لأي بيانات أصلاً (Fail Closed). تُعطَّل (لا تُحذف ولا يُخمَّن مستشفاها)
    كي يُفرض القيد؛ يعيد المالك إصدار مفتاح لمستشفى محدد صراحةً."""
    for name in ("ApiKey", "WebhookEndpoint"):
        apps.get_model("integrations", name).objects.filter(hospital__isnull=True, is_active=True).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("integrations", "0003_backfill_hospital")]
    operations = [migrations.RunPython(deactivate, migrations.RunPython.noop)]
