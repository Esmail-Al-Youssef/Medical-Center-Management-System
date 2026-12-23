from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """سلة المحذوفات للمستخدمين: عمودان اختياريان فقط (غير مدمّر، بلا تعديل بيانات)."""

    dependencies = [("accounts", "0016_branches_help_text")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="deleted_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True, verbose_name="تاريخ النقل للسلة"),
        ),
        migrations.AddField(
            model_name="user",
            name="deleted_by",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                to=settings.AUTH_USER_MODEL, verbose_name="نُقل للسلة بواسطة",
            ),
        ),
    ]
