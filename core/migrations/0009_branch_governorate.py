from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("core", "0008_backfill_catalog_branches")]

    operations = [
        migrations.AddField(
            model_name="branch",
            name="governorate",
            field=models.CharField(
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
    ]
