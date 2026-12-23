import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("accounts", "0002_add_lab_technician_role"),
        ("departments", "0001_initial"),
        ("patients", "0001_initial"),
        ("medical_records", "0001_initial"),
    ]
    operations = [
        migrations.CreateModel(
            name="LabTest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("code", models.CharField(max_length=30, unique=True, verbose_name="رمز التحليل")),
                ("name", models.CharField(max_length=160, unique=True, verbose_name="اسم التحليل")),
                ("specimen", models.CharField(blank=True, max_length=100, verbose_name="نوع العينة")),
                ("unit", models.CharField(blank=True, max_length=40, verbose_name="وحدة القياس")),
                ("reference_range", models.CharField(blank=True, max_length=120, verbose_name="المجال المرجعي")),
                ("price", models.DecimalField(decimal_places=2, default=0, max_digits=10, validators=[django.core.validators.MinValueValidator(0)], verbose_name="السعر")),
                ("is_active", models.BooleanField(default=True, verbose_name="نشط")),
            ],
            options={"verbose_name": "تحليل مخبري", "verbose_name_plural": "التحاليل المخبرية", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="LabOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("priority", models.CharField(choices=[("ROUTINE", "عادي"), ("URGENT", "مستعجل"), ("STAT", "طارئ جداً")], default="ROUTINE", max_length=10, verbose_name="الأولوية")),
                ("status", models.CharField(choices=[("ORDERED", "بانتظار سحب العينة"), ("COLLECTED", "تم سحب العينة"), ("PROCESSING", "قيد التحليل"), ("PARTIAL", "نتائج جزئية"), ("COMPLETED", "مكتمل"), ("CANCELLED", "ملغى")], db_index=True, default="ORDERED", max_length=12, verbose_name="الحالة")),
                ("clinical_notes", models.TextField(blank=True, verbose_name="ملاحظات سريرية")),
                ("collected_at", models.DateTimeField(blank=True, null=True, verbose_name="وقت سحب العينة")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_lab_orders", to=settings.AUTH_USER_MODEL, verbose_name="أنشأ الطلب")),
                ("ordered_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="lab_orders", to="departments.doctor", verbose_name="الطبيب الطالب")),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lab_orders", to="patients.patient", verbose_name="المريض")),
                ("visit", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="lab_orders", to="medical_records.visit", verbose_name="الزيارة")),
            ],
            options={"verbose_name": "طلب تحليل", "verbose_name_plural": "طلبات التحاليل", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="LabOrderItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("result_value", models.CharField(blank=True, max_length=200, verbose_name="النتيجة")),
                ("unit_snapshot", models.CharField(blank=True, max_length=40, verbose_name="وحدة القياس وقت الطلب")),
                ("reference_range_snapshot", models.CharField(blank=True, max_length=120, verbose_name="المجال المرجعي وقت الطلب")),
                ("result_notes", models.TextField(blank=True, verbose_name="ملاحظات النتيجة")),
                ("status", models.CharField(choices=[("PENDING", "بانتظار النتيجة"), ("RESULTED", "أُدخلت النتيجة"), ("VERIFIED", "تم اعتماد النتيجة")], default="PENDING", max_length=10, verbose_name="حالة النتيجة")),
                ("verified_at", models.DateTimeField(blank=True, null=True, verbose_name="وقت الاعتماد")),
                ("entered_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="entered_lab_results", to=settings.AUTH_USER_MODEL, verbose_name="أدخل النتيجة")),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="laboratory.laborder", verbose_name="طلب التحليل")),
                ("test", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="order_items", to="laboratory.labtest", verbose_name="التحليل")),
                ("verified_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="verified_lab_results", to=settings.AUTH_USER_MODEL, verbose_name="اعتمد النتيجة")),
            ],
            options={"verbose_name": "عنصر طلب مخبري", "verbose_name_plural": "عناصر الطلبات المخبرية", "ordering": ["test__name"]},
        ),
        migrations.AddIndex(model_name="laborder", index=models.Index(fields=["patient", "status"], name="laboratory_patient_status_idx")),
        migrations.AddIndex(model_name="laborder", index=models.Index(fields=["ordered_by", "created_at"], name="laboratory_doctor_created_idx")),
        migrations.AddConstraint(model_name="laborderitem", constraint=models.UniqueConstraint(fields=("order", "test"), name="lab_order_test_unique")),
    ]
