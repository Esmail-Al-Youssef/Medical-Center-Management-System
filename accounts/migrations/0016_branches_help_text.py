from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("accounts", "0015_manageraccess")]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="branches",
            field=models.ManyToManyField(
                blank=True,
                help_text="الفروع المعيّنة صراحةً ضمن مستشفى المستخدم فقط. بلا تعيين لا يصل الموظف لأي فرع.",
                related_name="staff",
                to="core.branch",
                verbose_name="الفروع المسموحة",
            ),
        ),
    ]
