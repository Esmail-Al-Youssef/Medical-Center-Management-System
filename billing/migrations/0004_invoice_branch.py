import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("billing", "0003_payment_idempotency_key"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="invoice",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="invoices", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
