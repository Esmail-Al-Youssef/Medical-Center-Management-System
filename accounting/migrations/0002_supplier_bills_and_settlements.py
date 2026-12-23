import decimal
import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0001_initial"),
        ("pharmacy", "0002_supplier_purchase_orders"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SupplierBill",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("total_amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))])),
                ("status", models.CharField(choices=[("OPEN", "غير مسددة"), ("PARTIAL", "مسددة جزئياً"), ("PAID", "مسددة بالكامل")], db_index=True, default="OPEN", max_length=8)),
                ("purchase_order", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_bill", to="pharmacy.purchaseorder", verbose_name="طلب الشراء")),
            ],
            options={"verbose_name": "ذمة مورد", "verbose_name_plural": "ذمم الموردين", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SupplierSettlement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))])),
                ("bill", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="settlements", to="accounting.supplierbill", verbose_name="ذمة المورد")),
                ("cash_movement", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_settlement", to="accounting.cashmovement", verbose_name="حركة الصندوق")),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_settlements_recorded", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "تسوية ذمة مورد", "verbose_name_plural": "تسويات ذمم الموردين", "ordering": ["-created_at"]},
        ),
    ]
