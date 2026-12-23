import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("radiology", "0003_radiology_file_content_validator"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="radiologyorder",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="radiology_orders", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
