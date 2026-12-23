from django.db import migrations, models


class Migration(migrations.Migration):
    """الفرع الرئيسي واحد لكل مستشفى بدل واحد في القاعدة كلها (مخطط فقط، بلا تعديل بيانات)."""

    dependencies = [("core", "0011_backfill_hospital")]

    operations = [
        migrations.RemoveConstraint(model_name="branch", name="core_single_main_branch"),
        migrations.AddConstraint(
            model_name="branch",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_main", True)), fields=("hospital",), name="core_single_main_branch_per_hospital"
            ),
        ),
    ]
