from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only (two columns). Idempotent on PostgreSQL like 0007/0009: ADD COLUMN IF NOT EXISTS."""

    dependencies = [
        ("accounts", "0009_user_avatar"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        'ALTER TABLE "accounts_user" ADD COLUMN IF NOT EXISTS "totp_secret" varchar(64) NOT NULL DEFAULT \'\';',
                        'ALTER TABLE "accounts_user" ALTER COLUMN "totp_secret" DROP DEFAULT;',
                        'ALTER TABLE "accounts_user" ADD COLUMN IF NOT EXISTS "totp_enabled" boolean NOT NULL DEFAULT false;',
                        'ALTER TABLE "accounts_user" ALTER COLUMN "totp_enabled" DROP DEFAULT;',
                    ],
                    reverse_sql=[
                        'ALTER TABLE "accounts_user" DROP COLUMN IF EXISTS "totp_enabled";',
                        'ALTER TABLE "accounts_user" DROP COLUMN IF EXISTS "totp_secret";',
                    ],
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="user",
                    name="totp_secret",
                    field=models.CharField(blank=True, max_length=64, verbose_name="مفتاح التحقق بخطوتين"),
                ),
                migrations.AddField(
                    model_name="user",
                    name="totp_enabled",
                    field=models.BooleanField(default=False, verbose_name="التحقق بخطوتين مفعّل"),
                ),
            ],
        ),
    ]
