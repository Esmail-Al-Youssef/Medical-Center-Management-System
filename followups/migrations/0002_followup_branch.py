import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("followups", "0001_initial"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="followup",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="followups", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
