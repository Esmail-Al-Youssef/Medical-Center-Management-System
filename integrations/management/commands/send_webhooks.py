"""يرسل Webhooks المعلّقة المستحقة (يعمل كل دقيقة في حاوية scheduler)."""
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from core.branches import unscoped
from integrations import webhooks
from subscriptions.guard import hospital_is_read_only
from integrations.models import WebhookDelivery


class Command(BaseCommand):
    help = "Deliver pending webhooks."

    def handle(self, *args, **options):
        from core import rls

        with unscoped():
            if rls.enabled():  # جداول التسليم لا تحمل hospital مباشرة: تُعالَج في سياق كل مستشفى على حدة
                from core.models import Hospital
                for hid in list(Hospital.objects.values_list("pk", flat=True)):
                    with rls.rls_context(hid):
                        self._run(hospital_id=hid)
                return None
            return self._run()

    def _run(self, hospital_id=None):
        due = WebhookDelivery.objects.filter(status=WebhookDelivery.Status.PENDING).filter(
            Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=timezone.now())).select_related("endpoint")
        if hospital_id is not None:
            due = due.filter(endpoint__hospital_id=hospital_id)
        due = due[:100]
        sent = failed = skipped = 0
        cache = {}
        for delivery in list(due):
            hospital_id = delivery.endpoint.hospital_id
            if hospital_id not in cache:
                cache[hospital_id] = hospital_id is None or hospital_is_read_only(hospital_id)
            if cache[hospital_id]:
                skipped += 1  # قراءة فقط أو نقطة نهاية بلا مستشفى: لا إرسال (Fail Closed)
                continue
            if webhooks.deliver(delivery):
                sent += 1
            else:
                failed += 1
        self.stdout.write(f"sent={sent} failed_or_retry={failed} skipped={skipped}")
