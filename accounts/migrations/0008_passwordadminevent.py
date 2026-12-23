"""Additive only: creates the append-only password-administration audit table.

No existing column or table is altered or removed.
"""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0007_user_must_change_password"),
    ]

    operations = [
        migrations.CreateModel(
            name="PasswordAdminEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("actor_username", models.CharField(blank=True, max_length=150)),
                ("target_username", models.CharField(blank=True, max_length=150)),
                (
                    "action",
                    models.CharField(
                        choices=[
                            ("SET_PASSWORD", "تعيين كلمة مرور"),
                            ("GENERATE_PASSWORD", "توليد كلمة مرور مؤقتة"),
                            ("FORCE_CHANGE_ON", "إلزام تغيير كلمة المرور"),
                            ("FORCE_CHANGE_OFF", "إلغاء إلزام تغيير كلمة المرور"),
                            ("END_SESSIONS", "إنهاء جلسات المستخدم"),
                            ("REAUTH_FAILED", "فشل تأكيد كلمة مرور المدير"),
                            ("RATE_LIMITED", "حجب مؤقت بسبب كثرة المحاولات"),
                            ("DENIED", "محاولة غير مصرّح بها"),
                        ],
                        max_length=24,
                    ),
                ),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("details", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                        related_name="password_admin_actions", to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "target",
                    models.ForeignKey(
                        blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                        related_name="password_admin_events", to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-id")},
        ),
        migrations.AddIndex(
            model_name="passwordadminevent",
            index=models.Index(fields=["actor", "action", "created_at"], name="accounts_pwevt_actor_idx"),
        ),
        migrations.AddIndex(
            model_name="passwordadminevent",
            index=models.Index(fields=["target", "created_at"], name="accounts_pwevt_target_idx"),
        ),
    ]
