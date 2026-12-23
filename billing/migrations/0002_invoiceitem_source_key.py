from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="invoiceitem",
            name="source_key",
            field=models.CharField(blank=True, max_length=120, null=True, unique=True, verbose_name="مفتاح مصدر آلي"),
        ),
    ]
