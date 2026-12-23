import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("core", "0009_branch_governorate")]

    operations = [
        migrations.CreateModel(
            name="Hospital",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("name", models.CharField(max_length=150, unique=True, verbose_name="اسم المستشفى")),
                ("name_en", models.CharField(blank=True, max_length=150, verbose_name="الاسم بالإنجليزية")),
                (
                    "governorate",
                    models.CharField(
                        blank=True, max_length=20, verbose_name="المحافظة",
                        choices=[
                            ("DAMASCUS", "دمشق"),
                            ("RIF_DIMASHQ", "ريف دمشق"),
                            ("ALEPPO", "حلب"),
                            ("HOMS", "حمص"),
                            ("HAMA", "حماة"),
                            ("LATAKIA", "اللاذقية"),
                            ("TARTUS", "طرطوس"),
                            ("IDLIB", "إدلب"),
                            ("DARAA", "درعا"),
                            ("SUWAYDA", "السويداء"),
                            ("QUNEITRA", "القنيطرة"),
                            ("DEIR_EZZOR", "دير الزور"),
                            ("RAQQA", "الرقة"),
                            ("HASAKAH", "الحسكة"),
                        ],
                    ),
                ),
                ("address", models.CharField(blank=True, max_length=255, verbose_name="العنوان")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="الهاتف")),
                ("is_active", models.BooleanField(default=True, verbose_name="نشط")),
            ],
            options={
                "verbose_name": "مستشفى",
                "verbose_name_plural": "المستشفيات",
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="branch",
            name="hospital",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="branches",
                to="core.hospital",
                verbose_name="المستشفى",
            ),
        ),
    ]
