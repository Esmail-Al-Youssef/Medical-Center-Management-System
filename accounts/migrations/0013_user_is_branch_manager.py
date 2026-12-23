from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("accounts", "0012_user_branches")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="is_branch_manager",
            field=models.BooleanField(
                default=False,
                help_text="مدير فرع: يرى بيانات فرعه فقط ويدير موظفيه، ولا يصل لإعدادات المركز العامة.",
                verbose_name="مدير فرع",
            ),
        ),
    ]
