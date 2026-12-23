import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("pharmacy", "0001_initial"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="Supplier",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("name", models.CharField(max_length=180, unique=True, verbose_name="اسم المورد")),
                ("contact_person", models.CharField(blank=True, max_length=160, verbose_name="جهة الاتصال")),
                ("phone", models.CharField(blank=True, max_length=30, verbose_name="الهاتف")),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="البريد الإلكتروني")),
                ("address", models.TextField(blank=True, verbose_name="العنوان")),
                ("is_active", models.BooleanField(db_index=True, default=True, verbose_name="فعال")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
            ], options={"verbose_name": "مورد", "verbose_name_plural": "الموردون", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PurchaseOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("status", models.CharField(choices=[("DRAFT", "مسودة"), ("RECEIVED", "مستلمة بالكامل"), ("CANCELLED", "ملغاة")], db_index=True, default="DRAFT", max_length=12, verbose_name="الحالة")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
                ("received_at", models.DateTimeField(blank=True, null=True, verbose_name="تاريخ الاستلام")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="pharmacy_purchase_orders", to=settings.AUTH_USER_MODEL, verbose_name="أنشأها")),
                ("received_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="pharmacy_purchase_orders_received", to=settings.AUTH_USER_MODEL, verbose_name="استلمها")),
                ("supplier", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_orders", to="pharmacy.supplier", verbose_name="المورد")),
            ], options={"verbose_name": "طلب شراء صيدلي", "verbose_name_plural": "طلبات الشراء الصيدلية", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="PurchaseOrderItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("batch_number", models.CharField(max_length=80, verbose_name="رقم التشغيلة")),
                ("expiry_date", models.DateField(verbose_name="تاريخ الانتهاء")),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)], verbose_name="الكمية")),
                ("unit_cost", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(0)], verbose_name="تكلفة الوحدة")),
                ("medication", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_order_items", to="pharmacy.medication", verbose_name="الدواء")),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="items", to="pharmacy.purchaseorder", verbose_name="طلب الشراء")),
            ], options={"verbose_name": "بند طلب شراء", "verbose_name_plural": "بنود طلب الشراء"},
        ),
        migrations.AddField(
            model_name="stockbatch", name="supplier",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="stock_batches", to="pharmacy.supplier", verbose_name="المورد المسجل"),
        ),
        migrations.AddConstraint(
            model_name="purchaseorderitem",
            constraint=models.UniqueConstraint(fields=("order", "medication"), name="pharm_po_med_unique"),
        ),
    ]
