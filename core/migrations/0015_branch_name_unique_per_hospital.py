from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("core", "0014_branch_hospital_not_null")]

    operations = [
        migrations.AlterField(
            model_name="branch",
            name="name",
            field=models.CharField(max_length=120, verbose_name="اسم الفرع"),
        ),
        migrations.AddConstraint(
            model_name="branch",
            constraint=models.UniqueConstraint(fields=("hospital", "name"), name="core_branch_unique_name_per_hospital"),
        ),
    ]
