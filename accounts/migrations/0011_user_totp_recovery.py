from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0010_user_totp"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="totp_recovery",
            field=models.TextField(blank=True, default="", verbose_name="رموز استرداد التحقق بخطوتين (مجزّأة)"),
            preserve_default=False,
        ),
    ]
