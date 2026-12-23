import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_main_branch_per_hospital"),
        ("integrations", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="apikey",
            name="hospital",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="api_keys", to="core.hospital", verbose_name="المستشفى",
            ),
        ),
        migrations.AddField(
            model_name="webhookendpoint",
            name="hospital",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="webhook_endpoints", to="core.hospital", verbose_name="المستشفى",
            ),
        ),
    ]
