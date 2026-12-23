from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("departments", "0003_specialty_branch"),
        ("core", "0008_backfill_catalog_branches"),
    ]

    operations = [
        migrations.AlterField(
            model_name="specialty",
            name="name",
            field=models.CharField(max_length=100, verbose_name="اسم التخصص"),
        ),
        migrations.AlterField(
            model_name="clinic",
            name="name",
            field=models.CharField(max_length=100, verbose_name="اسم العيادة"),
        ),
        migrations.AddConstraint(
            model_name="specialty",
            constraint=models.UniqueConstraint(fields=("branch", "name"), name="uniq_specialty_branch_name"),
        ),
        migrations.AddConstraint(
            model_name="clinic",
            constraint=models.UniqueConstraint(fields=("branch", "name"), name="uniq_clinic_branch_name"),
        ),
    ]
