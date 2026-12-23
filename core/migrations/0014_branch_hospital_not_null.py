import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("core", "0013_resolve_orphan_branches")]

    operations = [
        migrations.AlterField(
            model_name="branch",
            name="hospital",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="branches",
                to="core.hospital",
                verbose_name="المستشفى",
            ),
        ),
    ]
