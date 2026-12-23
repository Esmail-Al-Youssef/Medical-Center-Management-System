from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0004_deactivate_scopeless")]
    operations = [
        migrations.AddConstraint(
            model_name="apikey",
            constraint=models.CheckConstraint(
                condition=models.Q(("hospital__isnull", False), ("is_active", False), _connector="OR"), name="apikey_active_requires_hospital"),
        ),
        migrations.AddConstraint(
            model_name="webhookendpoint",
            constraint=models.CheckConstraint(
                condition=models.Q(("hospital__isnull", False), ("is_active", False), _connector="OR"), name="webhook_active_requires_hospital"),
        ),
    ]
