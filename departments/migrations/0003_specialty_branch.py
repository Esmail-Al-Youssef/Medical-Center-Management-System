import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("departments", "0002_clinic_branch"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="specialty",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="specialties", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
