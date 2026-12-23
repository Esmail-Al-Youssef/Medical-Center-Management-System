import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def create_opening_movements(apps, schema_editor):
    """Snapshot current batch balances as the ledger's cutover opening balances."""
    StockBatch = apps.get_model("pharmacy", "StockBatch")
    StockMovement = apps.get_model("pharmacy", "StockMovement")
    alias = schema_editor.connection.alias
    rows = []
    for batch in StockBatch.objects.using(alias).filter(quantity__gt=0).iterator():
        rows.append(StockMovement(
            batch_id=batch.pk,
            movement_type="OPENING",
            direction="IN",
            quantity=batch.quantity,
            recorded_by_id=None,
            created_at=batch.created_at,
            updated_at=batch.created_at,
        ))
        if len(rows) >= 500:
            StockMovement.objects.using(alias).bulk_create(rows)
            rows = []
    if rows:
        StockMovement.objects.using(alias).bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [
        ("pharmacy", "0003_medication_sale_price"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StockMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("movement_type", models.CharField(choices=[("OPENING", "رصيد افتتاحي عند تفعيل سجل الحركة"), ("RECEIPT", "استلام مباشر"), ("PURCHASE_RECEIPT", "استلام طلب شراء"), ("DISPENSE", "صرف دوائي")], max_length=20, verbose_name="نوع الحركة")),
                ("direction", models.CharField(choices=[("IN", "إدخال"), ("OUT", "إخراج")], max_length=3, verbose_name="الاتجاه")),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)], verbose_name="الكمية")),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="pharmacy.stockbatch", verbose_name="التشغيلة")),
                ("dispense_record", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="stock_movement", to="pharmacy.dispenserecord", verbose_name="عملية الصرف")),
                ("purchase_order_item", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="stock_movement", to="pharmacy.purchaseorderitem", verbose_name="بند طلب الشراء")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="pharmacy_stock_movements", to=settings.AUTH_USER_MODEL, verbose_name="سجلها")),
            ],
            options={"verbose_name": "حركة مخزون", "verbose_name_plural": "حركات المخزون", "ordering": ["-created_at", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="stockmovement",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(movement_type="DISPENSE", direction="OUT", dispense_record__isnull=False, purchase_order_item__isnull=True)
                    | models.Q(movement_type="PURCHASE_RECEIPT", direction="IN", dispense_record__isnull=True, purchase_order_item__isnull=False)
                    | models.Q(movement_type__in=["OPENING", "RECEIPT"], direction="IN", dispense_record__isnull=True, purchase_order_item__isnull=True)
                ),
                name="pharm_stock_move_valid_source",
            ),
        ),
        migrations.RunPython(create_opening_movements, migrations.RunPython.noop),
    ]
