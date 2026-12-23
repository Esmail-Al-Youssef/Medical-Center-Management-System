from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User, UserRole
from notifications.models import Notification

from .models import Medication, StockBatch


class CheckStockExpiryTests(TestCase):
    def setUp(self):
        self.pharmacist = User.objects.create_user("exp_ph", password="Str0ng-Pass-9x!", role=UserRole.PHARMACIST)
        self.medication = Medication.objects.create(code="EXP-1", name="دواء اختبار")

    def _run(self, **options):
        out = StringIO()
        call_command("check_stock_expiry", stdout=out, **options)
        return out.getvalue()

    def test_notifies_pharmacist_for_expiring_batch(self):
        StockBatch.objects.create(medication=self.medication, batch_number="B1", quantity=5,
                                  expiry_date=timezone.localdate() + timedelta(days=10))
        with self.captureOnCommitCallbacks(execute=True):
            self._run()
        self.assertEqual(Notification.objects.filter(user=self.pharmacist).count(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self._run()  # لا تكرار لغير المقروء
        self.assertEqual(Notification.objects.filter(user=self.pharmacist).count(), 1)

    def test_no_notification_when_nothing_expiring(self):
        StockBatch.objects.create(medication=self.medication, batch_number="B2", quantity=5,
                                  expiry_date=timezone.localdate() + timedelta(days=400))
        self._run()
        self.assertFalse(Notification.objects.filter(user=self.pharmacist).exists())
