import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="VisitFeedback",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("rating", models.PositiveSmallIntegerField(validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(5)], verbose_name="التقييم")),
                ("comment", models.CharField(blank=True, max_length=500, verbose_name="تعليق")),
                ("appointment", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="feedback", to="appointments.appointment", verbose_name="الموعد")),
            ],
            options={
                "verbose_name": "تقييم زيارة",
                "verbose_name_plural": "تقييمات الزيارات",
            },
        ),
    ]
