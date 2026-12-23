from django.db import migrations, models


def create_main_branch(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    if not Branch.objects.exists():
        Branch.objects.create(name="الفرع الرئيسي", is_main=True)


class Migration(migrations.Migration):

    dependencies = [("core", "0002_rolemoduleaccess")]

    operations = [
        migrations.CreateModel(
            name="Branch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("name", models.CharField(max_length=120, unique=True, verbose_name="اسم الفرع")),
                ("name_en", models.CharField(blank=True, max_length=120, verbose_name="الاسم بالإنجليزية")),
                ("address", models.CharField(blank=True, max_length=255, verbose_name="العنوان")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="الهاتف")),
                ("is_active", models.BooleanField(default=True, verbose_name="نشط")),
                ("is_main", models.BooleanField(default=False, verbose_name="الفرع الرئيسي")),
            ],
            options={
                "verbose_name": "فرع",
                "verbose_name_plural": "الفروع",
                "ordering": ["-is_main", "name"],
            },
        ),
        migrations.AddConstraint(
            model_name="branch",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_main", True)), fields=("is_main",), name="core_single_main_branch"
            ),
        ),
        migrations.RunPython(create_main_branch, migrations.RunPython.noop),
    ]
