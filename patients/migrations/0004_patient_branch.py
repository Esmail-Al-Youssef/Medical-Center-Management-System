import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("patients", "0003_patient_allergies_chronic"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="patients", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
