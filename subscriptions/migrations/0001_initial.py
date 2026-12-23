import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

CREATED = ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء"))
UPDATED = ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل"))
ID = ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"))


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("core", "0012_main_branch_per_hospital"),
    ]

    operations = [
        migrations.CreateModel(
            name="Plan",
            fields=[
                ID, CREATED, UPDATED,
                ("name", models.CharField(max_length=120, verbose_name="اسم الباقة")),
                ("period", models.CharField(choices=[("MONTHLY", "شهري"), ("YEARLY", "سنوي")], max_length=10, verbose_name="دورة الاشتراك")),
                ("description", models.CharField(blank=True, max_length=255, verbose_name="الوصف")),
                ("is_active", models.BooleanField(default=True, verbose_name="فعّالة")),
            ],
            options={"verbose_name": "باقة", "verbose_name_plural": "الباقات", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="PlanPrice",
            fields=[
                ID, CREATED, UPDATED,
                ("currency", models.CharField(choices=[("USD", "دولار أمريكي"), ("SYP", "ليرة سورية")], max_length=3, verbose_name="العملة")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, verbose_name="السعر")),
                ("plan", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prices", to="subscriptions.plan", verbose_name="الباقة")),
            ],
            options={"verbose_name": "سعر باقة", "verbose_name_plural": "أسعار الباقات"},
        ),
        migrations.CreateModel(
            name="Subscription",
            fields=[
                ID, CREATED, UPDATED,
                ("trial_started_at", models.DateTimeField(blank=True, editable=False, null=True, verbose_name="بداية التجربة")),
                ("paid_until", models.DateTimeField(blank=True, null=True, verbose_name="مدفوع حتى")),
                ("suspended", models.BooleanField(default=False, verbose_name="موقوف يدوياً")),
                ("hospital", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="subscription", to="core.hospital", verbose_name="المستشفى")),
                ("plan", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="subscriptions", to="subscriptions.plan", verbose_name="الباقة")),
            ],
            options={"verbose_name": "اشتراك", "verbose_name_plural": "الاشتراكات"},
        ),
        migrations.CreateModel(
            name="SubscriptionPayment",
            fields=[
                ID, CREATED, UPDATED,
                ("currency", models.CharField(choices=[("USD", "دولار أمريكي"), ("SYP", "ليرة سورية")], max_length=3, verbose_name="العملة")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, verbose_name="المبلغ")),
                ("reference", models.CharField(blank=True, max_length=120, verbose_name="مرجع الدفع")),
                ("note", models.CharField(blank=True, max_length=255, verbose_name="ملاحظة")),
                ("status", models.CharField(choices=[("PENDING", "معلّقة"), ("CONFIRMED", "مؤكَّدة"), ("REJECTED", "مرفوضة")], default="PENDING", max_length=10, verbose_name="الحالة")),
                ("decided_at", models.DateTimeField(blank=True, editable=False, null=True)),
                ("extended_to", models.DateTimeField(blank=True, editable=False, null=True, verbose_name="مُدِّد حتى")),
                ("created_by", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("decided_by", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="subscriptions.plan", verbose_name="الباقة")),
                ("subscription", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="subscriptions.subscription", verbose_name="الاشتراك")),
            ],
            options={"verbose_name": "دفعة اشتراك", "verbose_name_plural": "دفعات الاشتراكات", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SubscriptionEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event", models.CharField(max_length=30)),
                ("details", models.CharField(blank=True, max_length=255)),
                ("at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="subscription_events", to="core.hospital")),
            ],
            options={"ordering": ["-at", "-id"]},
        ),
        migrations.AddConstraint(
            model_name="planprice",
            constraint=models.UniqueConstraint(fields=("plan", "currency"), name="subscriptions_one_price_per_currency"),
        ),
        migrations.AddConstraint(
            model_name="planprice",
            constraint=models.CheckConstraint(condition=models.Q(("amount__gte", 0)), name="subscriptions_price_non_negative"),
        ),
        migrations.AddConstraint(
            model_name="subscriptionpayment",
            constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="subscriptions_payment_positive"),
        ),
    ]
