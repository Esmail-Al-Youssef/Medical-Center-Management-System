from django.db import migrations


def forwards(apps, schema_editor):
    """مستشفى قائم بلا اشتراك: يُنشأ اشتراك بلا تجربة ولا مدة مدفوعة وبعلامة «بحاجة لمراجعة المالك» (قراءة فقط حتى يقرر المالك).
    ومن مُنح سابقاً «اشتراكاً انتقالياً» بالهجرة القديمة (بلا أي دفعة مؤكدة) تُسحب مدته المجانية ويُسجَّل القيم السابقة في سجل الأحداث."""
    Hospital = apps.get_model("core", "Hospital")
    Subscription = apps.get_model("subscriptions", "Subscription")
    Event = apps.get_model("subscriptions", "SubscriptionEvent")
    Payment = apps.get_model("subscriptions", "SubscriptionPayment")
    for hospital in Hospital.objects.all():
        sub = Subscription.objects.filter(hospital=hospital).first()
        if sub is None:
            Subscription.objects.create(hospital=hospital, needs_review=True)
            Event.objects.create(hospital=hospital, event="REVIEW_REQUIRED", details="مستشفى قائم بلا سياسة اشتراك معتمدة: بانتظار قرار المالك")
            continue
        legacy = Event.objects.filter(hospital=hospital, event="MIGRATED", details__startswith="اشتراك انتقالي").exists()
        confirmed = Payment.objects.filter(subscription=sub, status="CONFIRMED").exists()
        if legacy and not confirmed and not sub.needs_review:
            before = f"trial_started_at={sub.trial_started_at}; paid_until={sub.paid_until}"
            sub.paid_until = None
            sub.needs_review = True
            sub.save(update_fields=["paid_until", "needs_review"])
            Event.objects.create(hospital=hospital, event="LEGACY_GRANT_REVOKED", details=f"سُحب الاشتراك الانتقالي غير المعتمد؛ القيم السابقة: {before}")


class Migration(migrations.Migration):

    dependencies = [
        ("subscriptions", "0003_subscription_needs_review"),
        ("core", "0014_branch_hospital_not_null"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
