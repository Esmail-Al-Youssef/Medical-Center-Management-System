from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pharmacy", "0008_medication_branch"),
        ("core", "0008_backfill_catalog_branches"),
    ]

    operations = [
        migrations.AlterField(
            model_name="medication",
            name="code",
            field=models.CharField(max_length=40, verbose_name="رمز الدواء"),
        ),
        migrations.AlterField(
            model_name="supplier",
            name="name",
            field=models.CharField(max_length=180, verbose_name="اسم المورد"),
        ),
        migrations.AddConstraint(
            model_name="medication",
            constraint=models.UniqueConstraint(fields=("branch", "code"), name="uniq_medication_branch_code"),
        ),
        migrations.AddConstraint(
            model_name="supplier",
            constraint=models.UniqueConstraint(fields=("branch", "name"), name="uniq_supplier_branch_name"),
        ),
    ]
