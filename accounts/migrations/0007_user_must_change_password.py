from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only: one boolean column with a False default; no data is touched.

    Idempotent on PostgreSQL: if the column already exists in the database
    (added by an earlier run), the SQL step is a no-op and only Django's
    migration state is updated.
    """

    dependencies = [
        ("accounts", "0006_alter_user_managers"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        'ALTER TABLE "accounts_user" ADD COLUMN IF NOT EXISTS "must_change_password" boolean NOT NULL DEFAULT false;',
                        'ALTER TABLE "accounts_user" ALTER COLUMN "must_change_password" DROP DEFAULT;',
                    ],
                    reverse_sql='ALTER TABLE "accounts_user" DROP COLUMN IF EXISTS "must_change_password";',
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="user",
                    name="must_change_password",
                    field=models.BooleanField(
                        default=False,
                        help_text="عند التفعيل يُحوَّل المستخدم إلى صفحة تغيير كلمة المرور ولا يستطيع استخدام النظام قبل تغييرها.",
                        verbose_name="إلزام تغيير كلمة المرور",
                    ),
                ),
            ],
        ),
    ]
