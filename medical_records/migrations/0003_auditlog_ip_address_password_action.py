from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only: nullable ip_address column + a new choice value (choices are not enforced in the database).

    Idempotent on PostgreSQL: the column is added only if it does not already exist.
    """

    dependencies = [
        ("medical_records", "0002_vital_signs"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql='ALTER TABLE "medical_records_auditlog" ADD COLUMN IF NOT EXISTS "ip_address" inet NULL;',
                    reverse_sql='ALTER TABLE "medical_records_auditlog" DROP COLUMN IF EXISTS "ip_address";',
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="auditlog",
                    name="ip_address",
                    field=models.GenericIPAddressField(blank=True, null=True, verbose_name="عنوان IP"),
                ),
            ],
        ),
        migrations.AlterField(
            model_name="auditlog",
            name="action",
            field=models.CharField(
                choices=[
                    ("CREATE", "إنشاء"),
                    ("UPDATE", "تعديل"),
                    ("DELETE", "حذف"),
                    ("VIEW", "عرض"),
                    ("PASSWORD", "عملية كلمة مرور"),
                ],
                max_length=10,
                verbose_name="الإجراء",
            ),
        ),
    ]
