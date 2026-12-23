from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("subscriptions", "0002_legacy_hospital_subscription")]

    operations = [
        migrations.AddField(
            model_name="subscription",
            name="needs_review",
            field=models.BooleanField(default=False, verbose_name="بحاجة لمراجعة المالك"),
        ),
    ]
