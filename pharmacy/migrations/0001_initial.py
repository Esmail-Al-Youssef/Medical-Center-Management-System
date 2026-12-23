import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("accounts", "0003_add_pharmacist_role"),
        ("patients", "0001_initial"),
        ("medical_records", "0001_initial"),
    ]
    operations = [
        migrations.CreateModel(
            name="Medication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("code", models.CharField(max_length=40, unique=True, verbose_name="رمز الدواء")),
                ("name", models.CharField(db_index=True, max_length=180, verbose_name="اسم الدواء")),
                ("generic_name", models.CharField(blank=True, max_length=180, verbose_name="الاسم العلمي")),
                ("dosage_form", models.CharField(blank=True, max_length=80, verbose_name="الشكل الصيدلاني")),
                ("strength", models.CharField(blank=True, max_length=80, verbose_name="التركيز")),
                ("unit", models.CharField(default="وحدة", max_length=40, verbose_name="وحدة الصرف")),
                ("reorder_level", models.PositiveIntegerField(default=0, verbose_name="حد إعادة الطلب")),
                ("is_active", models.BooleanField(db_index=True, default=True, verbose_name="فعال")),
            ], options={"verbose_name": "دواء", "verbose_name_plural": "دليل الأدوية", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="Prescription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("status", models.CharField(choices=[("OPEN", "قيد الصرف"), ("PARTIAL", "مصروفة جزئياً"), ("DISPENSED", "مصروفة بالكامل"), ("CANCELLED", "ملغاة")], db_index=True, default="OPEN", max_length=12, verbose_name="الحالة")),
                ("notes", models.TextField(blank=True, verbose_name="ملاحظات")),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prescriptions", to="patients.patient", verbose_name="المريض")),
                ("prescribed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prescriptions_written", to=settings.AUTH_USER_MODEL, verbose_name="الطبيب الواصف")),
                ("visit", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="prescriptions", to="medical_records.visit", verbose_name="الزيارة")),
            ], options={"verbose_name": "وصفة طبية", "verbose_name_plural": "الوصفات الطبية", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="StockBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("batch_number", models.CharField(max_length=80, verbose_name="رقم التشغيلة")),
                ("expiry_date", models.DateField(db_index=True, verbose_name="تاريخ الانتهاء")),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(0)], verbose_name="الكمية المتبقية")),
                ("purchase_unit_cost", models.DecimalField(decimal_places=2, default=0, max_digits=12, validators=[django.core.validators.MinValueValidator(0)], verbose_name="تكلفة الوحدة")),
                ("supplier_name", models.CharField(blank=True, max_length=180, verbose_name="المورد")),
                ("medication", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="batches", to="pharmacy.medication", verbose_name="الدواء")),
            ], options={"verbose_name": "تشغيلة مخزون", "verbose_name_plural": "تشغيلات المخزون", "ordering": ["expiry_date", "id"]},
        ),
        migrations.CreateModel(
            name="PrescriptionItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("dose", models.CharField(max_length=120, verbose_name="الجرعة")),
                ("route", models.CharField(blank=True, max_length=80, verbose_name="طريقة الاستخدام")),
                ("frequency", models.CharField(max_length=120, verbose_name="التكرار")),
                ("duration", models.CharField(max_length=80, verbose_name="المدة")),
                ("quantity_prescribed", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)], verbose_name="الكمية المطلوبة")),
                ("quantity_dispensed", models.PositiveIntegerField(default=0, verbose_name="الكمية المصروفة")),
                ("instructions", models.TextField(blank=True, verbose_name="تعليمات")),
                ("medication", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prescription_items", to="pharmacy.medication", verbose_name="الدواء")),
                ("prescription", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="items", to="pharmacy.prescription", verbose_name="الوصفة")),
            ], options={"verbose_name": "بند وصفة", "verbose_name_plural": "بنود الوصفة"},
        ),
        migrations.CreateModel(
            name="DispenseRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)], verbose_name="الكمية المصروفة")),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispenses", to="pharmacy.stockbatch", verbose_name="التشغيلة")),
                ("dispensed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="pharmacy_dispenses", to=settings.AUTH_USER_MODEL, verbose_name="الصيدلي")),
                ("prescription_item", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dispenses", to="pharmacy.prescriptionitem", verbose_name="بند الوصفة")),
            ], options={"verbose_name": "عملية صرف", "verbose_name_plural": "عمليات الصرف", "ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(model_name="stockbatch", constraint=models.UniqueConstraint(fields=("medication", "batch_number"), name="pharmacy_med_batch_unique")),
        migrations.AddIndex(model_name="stockbatch", index=models.Index(fields=["medication", "expiry_date"], name="pharm_med_exp_idx")),
        migrations.AddConstraint(model_name="prescriptionitem", constraint=models.UniqueConstraint(fields=("prescription", "medication"), name="pharmacy_prescription_med_unique")),
    ]
