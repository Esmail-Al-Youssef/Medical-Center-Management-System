from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0011_user_totp_recovery"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="branches",
            field=models.ManyToManyField(
                blank=True,
                help_text="اتركه فارغاً للسماح بكل الفروع. مدير النظام يصل لكل الفروع دائماً.",
                related_name="staff",
                to="core.branch",
                verbose_name="الفروع المسموحة",
            ),
        ),
    ]
