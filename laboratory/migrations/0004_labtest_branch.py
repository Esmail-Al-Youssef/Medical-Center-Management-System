import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("laboratory", "0003_laborder_branch"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="labtest",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="lab_tests", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
