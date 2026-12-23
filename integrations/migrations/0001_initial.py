import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ApiKey",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("name", models.CharField(max_length=120, verbose_name="اسم الجهة/النظام")),
                ("prefix", models.CharField(editable=False, max_length=12, unique=True, verbose_name="بادئة المفتاح")),
                ("key_hash", models.CharField(editable=False, max_length=64)),
                ("scopes", models.CharField(default="appointments:read", help_text="المتاح: appointments:read, patients:read", max_length=200, verbose_name="الصلاحيات (مفصولة بفواصل)")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعال")),
                ("last_used_at", models.DateTimeField(blank=True, editable=False, null=True, verbose_name="آخر استخدام")),
                ("created_by", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="api_keys", to=settings.AUTH_USER_MODEL, verbose_name="أنشأه")),
            ],
            options={
                "verbose_name": "مفتاح API",
                "verbose_name_plural": "مفاتيح API",
            },
        ),
        migrations.CreateModel(
            name="WebhookEndpoint",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("name", models.CharField(max_length=120, verbose_name="الاسم")),
                ("url", models.URLField(max_length=300, verbose_name="العنوان (https)")),
                ("secret", models.CharField(max_length=80, verbose_name="السر المشترك للتوقيع")),
                ("events", models.CharField(default="appointment.created,appointment.cancelled,payment.recorded", help_text="المتاح: appointment.created, appointment.cancelled, payment.recorded", max_length=200, verbose_name="الأحداث (مفصولة بفواصل)")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعال")),
            ],
            options={
                "verbose_name": "نقطة Webhook",
                "verbose_name_plural": "نقاط Webhook",
            },
        ),
        migrations.CreateModel(
            name="WebhookDelivery",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("event", models.CharField(max_length=60, verbose_name="الحدث")),
                ("payload", models.JSONField(verbose_name="المحتوى")),
                ("status", models.CharField(choices=[("PENDING", "بانتظار الإرسال"), ("SENT", "أُرسل"), ("FAILED", "فشل نهائياً")], db_index=True, default="PENDING", max_length=10, verbose_name="الحالة")),
                ("attempts", models.PositiveSmallIntegerField(default=0, verbose_name="المحاولات")),
                ("next_attempt_at", models.DateTimeField(blank=True, null=True, verbose_name="المحاولة التالية")),
                ("last_error", models.CharField(blank=True, max_length=300, verbose_name="آخر خطأ")),
                ("delivered_at", models.DateTimeField(blank=True, null=True, verbose_name="وقت التسليم")),
                ("endpoint", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="deliveries", to="integrations.webhookendpoint", verbose_name="النقطة")),
            ],
            options={
                "verbose_name": "عملية تسليم Webhook",
                "verbose_name_plural": "عمليات تسليم Webhook",
                "ordering": ["-id"],
            },
        ),
    ]
