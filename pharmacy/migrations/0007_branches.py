import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pharmacy", "0006_druginteraction"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="prescription",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="prescriptions", to="core.branch", verbose_name="الفرع"
            ),
        ),
        migrations.AddField(
            model_name="stockbatch",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="stock_batches", to="core.branch", verbose_name="الفرع"
            ),
        ),
        migrations.AddField(
            model_name="purchaseorder",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_orders", to="core.branch", verbose_name="الفرع"
            ),
        ),
        migrations.AddField(
            model_name="supplier",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="suppliers", to="core.branch", verbose_name="الفرع"
            ),
        ),
            migrations.RemoveConstraint(model_name="stockbatch", name="pharmacy_med_batch_unique"),
        migrations.AddConstraint(
            model_name="stockbatch",
            constraint=models.UniqueConstraint(fields=("branch", "medication", "batch_number"), name="pharmacy_branch_med_batch_unique"),
        ),
    ]
