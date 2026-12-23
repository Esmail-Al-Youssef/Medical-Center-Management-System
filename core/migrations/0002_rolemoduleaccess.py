from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("core", "0001_clinicprofile")]

    operations = [
        migrations.CreateModel(
            name="RoleModuleAccess",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("role", models.CharField(max_length=30, verbose_name="الدور")),
                ("module", models.CharField(max_length=30, verbose_name="الوحدة")),
                ("allowed", models.BooleanField(verbose_name="مسموح")),
            ],
            options={
                "verbose_name": "صلاحية وحدة لدور",
                "verbose_name_plural": "صلاحيات الوحدات",
            },
        ),
        migrations.AddConstraint(
            model_name="rolemoduleaccess",
            constraint=models.UniqueConstraint(fields=("role", "module"), name="uniq_role_module_access"),
        ),
    ]
