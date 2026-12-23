from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("patients", "0002_patient_user"),
    ]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="allergies",
            field=models.TextField(blank=True, default="", verbose_name="الحساسية الدوائية والغذائية"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="patient",
            name="chronic_conditions",
            field=models.TextField(blank=True, default="", verbose_name="الأمراض المزمنة"),
            preserve_default=False,
        ),
    ]
