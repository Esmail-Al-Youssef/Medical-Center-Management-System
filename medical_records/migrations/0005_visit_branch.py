import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("medical_records", "0004_auditlog_created_at_index"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="visit",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="visits", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
