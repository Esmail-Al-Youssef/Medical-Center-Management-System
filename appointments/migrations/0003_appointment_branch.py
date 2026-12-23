import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0002_visitfeedback"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="appointments", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
