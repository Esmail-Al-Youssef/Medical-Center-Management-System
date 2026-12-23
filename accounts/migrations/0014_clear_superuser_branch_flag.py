from django.db import migrations


def clear_flag(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(is_superuser=True, is_branch_manager=True).update(is_branch_manager=False)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0013_user_is_branch_manager")]
    operations = [migrations.RunPython(clear_flag, migrations.RunPython.noop)]
