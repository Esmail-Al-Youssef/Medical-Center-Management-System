from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("laboratory", "0004_labtest_branch"),
        ("core", "0008_backfill_catalog_branches"),
    ]

    operations = [
        migrations.AlterField(
            model_name="labtest",
            name="code",
            field=models.CharField(max_length=30, verbose_name="رمز التحليل"),
        ),
        migrations.AlterField(
            model_name="labtest",
            name="name",
            field=models.CharField(max_length=160, verbose_name="اسم التحليل"),
        ),
        migrations.AddConstraint(
            model_name="labtest",
            constraint=models.UniqueConstraint(fields=("branch", "code"), name="uniq_labtest_branch_code"),
        ),
        migrations.AddConstraint(
            model_name="labtest",
            constraint=models.UniqueConstraint(fields=("branch", "name"), name="uniq_labtest_branch_name"),
        ),
    ]
