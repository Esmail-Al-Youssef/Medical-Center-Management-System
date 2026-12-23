from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("billing", "0002_invoiceitem_source_key")]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="idempotency_key",
            field=models.UUIDField(blank=True, null=True, unique=True, verbose_name="مفتاح منع تكرار الطلب"),
        ),
    ]
