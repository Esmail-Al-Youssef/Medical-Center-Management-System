from django.db import migrations, models


class Migration(migrations.Migration):
    """help_text only (docs reference updated); no schema or data change."""

    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="notification",
            name="external_send_failed",
            field=models.BooleanField(
                default=False,
                help_text="يُستخدم لاحقاً عند تفعيل تكامل خارجي فعلي، لتسجيل الفشل دون إفساد بيانات الموعد/التحويل المرتبط (docs/ARCHITECTURE.md §13).",
                verbose_name="فشل الإرسال الخارجي",
            ),
        ),
    ]
