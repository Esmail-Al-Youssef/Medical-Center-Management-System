import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("laboratory", "0002_laborder_invoice_and_price_snapshot"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="laborder",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="lab_orders", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
