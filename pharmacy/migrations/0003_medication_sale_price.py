import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("pharmacy", "0002_supplier_purchase_orders")]

    operations = [
        migrations.AddField(
            model_name="medication",
            name="sale_price",
            field=models.DecimalField(
                decimal_places=2, default=0, max_digits=12,
                validators=[django.core.validators.MinValueValidator(0)],
                verbose_name="سعر البيع للمريض",
            ),
        ),
    ]
