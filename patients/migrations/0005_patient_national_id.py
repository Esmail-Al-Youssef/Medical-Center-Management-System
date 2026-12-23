from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("patients", "0004_patient_branch"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="known_branches",
            field=models.ManyToManyField(blank=True, related_name="known_patients", to="core.branch", verbose_name="فروع أخرى تتابع المريض"),
        ),
        migrations.AddField(
            model_name="patient",
            name="national_id",
            field=models.CharField(
                blank=True,
                help_text="فريد على مستوى كل الفروع؛ يمنع تسجيل المريض مرتين.",
                max_length=15,
                null=True,
                unique=True,
                verbose_name="الرقم الوطني",
            ),
        ),
        migrations.AddField(
            model_name="patient",
            name="mother_name",
            field=models.CharField(blank=True, default="", max_length=150, verbose_name="اسم الأم"),
            preserve_default=False,
        ),
    ]
