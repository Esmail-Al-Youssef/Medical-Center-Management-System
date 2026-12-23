# Generated for the nursing vital-signs workflow.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("medical_records", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="VitalSigns",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("blood_pressure_systolic", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="ضغط الدم الانقباضي")),
                ("blood_pressure_diastolic", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="ضغط الدم الانبساطي")),
                ("heart_rate", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="النبض/دقيقة")),
                ("temperature_celsius", models.DecimalField(blank=True, decimal_places=1, max_digits=4, null=True, verbose_name="الحرارة °م")),
                ("respiratory_rate", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="معدل التنفس/دقيقة")),
                ("oxygen_saturation", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="تشبع الأكسجين %")),
                ("weight_kg", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="الوزن كغ")),
                ("height_cm", models.DecimalField(blank=True, decimal_places=1, max_digits=5, null=True, verbose_name="الطول سم")),
                ("note", models.TextField(blank=True, verbose_name="ملاحظة تمريضية")),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="vital_signs_recorded", to=settings.AUTH_USER_MODEL, verbose_name="الممرض المسجل")),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="vital_signs_records", to="medical_records.visit", verbose_name="الزيارة")),
            ],
            options={
                "verbose_name": "قياس علامات حيوية",
                "verbose_name_plural": "قياسات العلامات الحيوية",
                "ordering": ["-created_at"],
                "constraints": [
                    models.CheckConstraint(check=models.Q(blood_pressure_systolic__isnull=True) | models.Q(blood_pressure_diastolic__isnull=True) | models.Q(blood_pressure_systolic__gt=models.F("blood_pressure_diastolic")), name="medical_vitals_systolic_gt_diastolic"),
                    models.CheckConstraint(check=models.Q(oxygen_saturation__isnull=True) | models.Q(oxygen_saturation__lte=100), name="medical_vitals_spo2_lte_100"),
                ],
            },
        ),
    ]
