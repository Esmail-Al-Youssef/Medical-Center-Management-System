"""ينبّه الصيادلة (إشعار داخلي) بالتشغيلات المنتهية أو القريبة من الانتهاء.

التشغيل اليومي (Windows): scripts/register_daily_tasks.ps1 يسجّله في Task Scheduler. يدوياً:
    python manage.py check_stock_expiry [--days 30]
لا يكرّر إشعاراً مطابقاً ما دام غير مقروء.
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.models import User, UserRole
from notifications.models import NotificationType
from notifications.signals import notify_users

from core.branches import unscoped
from core.models import Hospital
from pharmacy.models import StockBatch
from subscriptions.guard import hospital_is_read_only


class Command(BaseCommand):
    help = "Notify pharmacists about expired / soon-to-expire stock batches."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=getattr(settings, "MCMS_EXPIRY_WARNING_DAYS", 30))

    def handle(self, *args, **options):
        with unscoped():  # أمر صيانة: يدور على كل مستشفى على حدة، ويتخطى مستشفى القراءة فقط
            return self._run(options)

    def _run(self, options):
        days = options["days"]
        today = timezone.localdate()
        total = 0
        for hospital in Hospital.objects.filter(is_active=True):
            if hospital_is_read_only(hospital.pk):
                continue
            batches = StockBatch.objects.filter(branch__hospital=hospital, quantity__gt=0, expiry_date__lte=today + timedelta(days=days))
            expired = batches.filter(expiry_date__lte=today).count()
            soon = batches.filter(expiry_date__gt=today).count()
            self.stdout.write(f"{hospital}: expired={expired} soon={soon} (window {days} days)")
            if not (expired or soon):
                continue
            message = _("تنبيه صلاحية الأدوية: %(expired)s تشغيلة منتهية و%(soon)s تنتهي خلال %(days)s يوماً.") % {
                "expired": expired, "soon": soon, "days": days}
            pharmacists = list(User.objects.filter(role=UserRole.PHARMACIST, is_active=True, hospital_membership__hospital=hospital))
            notify_users(pharmacists, NotificationType.GENERAL, message)
            total += len(pharmacists)
        self.stdout.write(f"notified {total} pharmacist(s)")
