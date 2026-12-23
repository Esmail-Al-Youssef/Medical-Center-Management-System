import core.models
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ClinicProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(blank=True, max_length=120, verbose_name="اسم المركز")),
                ("name_en", models.CharField(blank=True, max_length=120, verbose_name="اسم المركز بالإنجليزية")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="هاتف المركز")),
                ("address", models.CharField(blank=True, max_length=250, verbose_name="عنوان المركز")),
                ("footer_note", models.CharField(blank=True, max_length=250, verbose_name="ملاحظة أسفل المطبوعات")),
                ("logo", models.FileField(blank=True, upload_to=core.models.clinic_logo_path, verbose_name="الشعار")),
            ],
            options={
                "verbose_name": "هوية المركز",
                "verbose_name_plural": "هوية المركز",
            },
        ),
    ]
