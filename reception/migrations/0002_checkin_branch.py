import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reception", "0001_initial"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="checkin",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="checkins", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
