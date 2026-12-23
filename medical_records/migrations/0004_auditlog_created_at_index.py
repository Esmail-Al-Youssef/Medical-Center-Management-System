from django.db import migrations, models


class Migration(migrations.Migration):
    """Index only (no data change): speeds up the admin activity-log screen (ORDER BY created_at DESC)."""

    dependencies = [
        ("medical_records", "0003_auditlog_ip_address_password_action"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="auditlog",
            index=models.Index(fields=["created_at"], name="audit_created_idx"),
        ),
    ]
