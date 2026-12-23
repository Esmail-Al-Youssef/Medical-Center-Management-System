import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("patients", "0005_patient_national_id"),
        ("core", "0012_main_branch_per_hospital"),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientIdentity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("identity_number", models.CharField(blank=True, editable=False, max_length=20, unique=True, verbose_name="رقم الهوية الموحّدة")),
                ("full_name", models.CharField(max_length=150, verbose_name="الاسم الكامل")),
                ("mother_name", models.CharField(blank=True, max_length=150, verbose_name="اسم الأم")),
                ("birth_date", models.DateField(verbose_name="تاريخ الميلاد")),
                ("gender", models.CharField(max_length=10, verbose_name="الجنس")),
                ("national_id", models.CharField(blank=True, max_length=15, null=True, verbose_name="الرقم الوطني")),
            ],
            options={"verbose_name": "هوية مريض", "verbose_name_plural": "هويات المرضى", "ordering": ["-created_at"]},
        ),
        migrations.AddField(
            model_name="patient",
            name="hospital",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="patients", to="core.hospital", verbose_name="المستشفى",
            ),
        ),
        migrations.AddField(
            model_name="patient",
            name="identity",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="patient_files", to="patients.patientidentity", verbose_name="الهوية الموحّدة",
            ),
        ),
        migrations.AlterField(
            model_name="patient",
            name="national_id",
            field=models.CharField(
                blank=True,
                help_text="فريد على مستوى كل الفروع؛ يمنع تسجيل المريض مرتين.",
                max_length=15,
                null=True,
                verbose_name="الرقم الوطني",
            ),
        ),
        migrations.AddConstraint(
            model_name="patient",
            constraint=models.UniqueConstraint(
                condition=models.Q(("national_id__isnull", False)),
                fields=("hospital", "national_id"),
                name="patients_national_id_unique_per_hospital",
            ),
        ),
    ]
