import django.db.models.deletion
from django.db import migrations, models


def backfill(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    main = Branch.objects.filter(is_main=True).first() or Branch.objects.order_by("pk").first()
    if main is None:
        return
    apps.get_model("core", "ClinicProfile").objects.filter(branch__isnull=True).update(branch=main)
    apps.get_model("core", "RoleModuleAccess").objects.filter(branch__isnull=True).update(branch=main)


class Migration(migrations.Migration):

    dependencies = [("core", "0006_backfill_module_branches")]

    operations = [
        migrations.AddField(
            model_name="clinicprofile",
            name="branch",
            field=models.OneToOneField(
                blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="profile",
                to="core.branch", verbose_name="الفرع",
            ),
        ),
        migrations.AddField(
            model_name="rolemoduleaccess",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="module_access",
                to="core.branch", verbose_name="الفرع",
            ),
        ),
        migrations.RemoveConstraint(model_name="rolemoduleaccess", name="uniq_role_module_access"),
        migrations.AddConstraint(
            model_name="rolemoduleaccess",
            constraint=models.UniqueConstraint(fields=("branch", "role", "module"), name="uniq_branch_role_module_access"),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
