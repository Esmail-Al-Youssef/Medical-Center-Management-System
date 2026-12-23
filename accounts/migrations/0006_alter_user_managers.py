from django.db import migrations


class Migration(migrations.Migration):
    """Schema-neutral: aligns the migration state with MedicalCenterUserManager (use_in_migrations=False)."""

    dependencies = [
        ("accounts", "0005_password_reset_otp"),
    ]

    operations = [
        migrations.AlterModelManagers(
            name="user",
            managers=[],
        ),
    ]
