import accounts.models
from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only: one nullable-by-default text column (empty string); no data is touched.

    Idempotent on PostgreSQL (same pattern as 0007): ADD COLUMN IF NOT EXISTS, state updated separately.
    """

    dependencies = [
        ("accounts", "0008_passwordadminevent"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        'ALTER TABLE "accounts_user" ADD COLUMN IF NOT EXISTS "avatar" varchar(100) NOT NULL DEFAULT \'\';',
                        'ALTER TABLE "accounts_user" ALTER COLUMN "avatar" DROP DEFAULT;',
                    ],
                    reverse_sql='ALTER TABLE "accounts_user" DROP COLUMN IF EXISTS "avatar";',
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="user",
                    name="avatar",
                    field=models.FileField(
                        blank=True,
                        help_text="صورة اختيارية تظهر في الشريط العلوي (JPG أو PNG أو WebP حتى 2 ميغابايت).",
                        upload_to=accounts.models.avatar_upload_path,
                        verbose_name="الصورة الشخصية",
                    ),
                ),
            ],
        ),
    ]
