import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pharmacy", "0007_branches"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="medication",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="medications", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
