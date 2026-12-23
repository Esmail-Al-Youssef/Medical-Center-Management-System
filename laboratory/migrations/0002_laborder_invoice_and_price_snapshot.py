import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0002_invoiceitem_source_key"),
        ("laboratory", "0001_initial"),
    ]
    operations = [
        migrations.AddField(
            model_name="laborder",
            name="invoice",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="laboratory_order", to="billing.invoice", verbose_name="الفاتورة المرتبطة"),
        ),
        migrations.AddField(
            model_name="laborderitem",
            name="price_snapshot",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name="السعر وقت الطلب"),
        ),
    ]
