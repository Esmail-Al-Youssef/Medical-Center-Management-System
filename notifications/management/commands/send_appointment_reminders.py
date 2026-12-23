"""يرسل تذكيراً للمرضى بمواعيدهم القادمة (افتراضياً خلال 24 ساعة) مرة واحدة لكل موعد.

    python manage.py send_appointment_reminders [--hours 24] [--dry-run]

يُشغَّل يومياً عبر scripts/register_daily_tasks.ps1. القناة من MCMS_REMINDER_BACKEND (انظر reminder_backends.py).
الفاشل يُعاد حتى 3 محاولات؛ الموعد الملغى/المنتهي لا يُذكَّر به.
"""
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from core.branches import unscoped
from subscriptions.guard import hospital_is_read_only
from appointments.models import ACTIVE_APPOINTMENT_STATUSES, Appointment
from notifications import reminder_backends
from notifications.models import AppointmentReminder

MAX_ATTEMPTS = 3
KIND = "H24"


class Command(BaseCommand):
    help = "Send appointment reminders to patients (once per appointment)."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        from core import rls

        with unscoped():  # أمر صيانة: يدور على كل المستشفيات صراحةً، ويتخطى مستشفى القراءة فقط
            if rls.enabled():  # RLS: سياق مستشفى واحد لكل معاملة، لا قراءة عابرة للمستشفيات
                from core.models import Hospital
                for hid in list(Hospital.objects.values_list("pk", flat=True)):
                    with rls.rls_context(hid):
                        self._run(options, hospital_id=hid)
                return None
            return self._run(options)

    def _run(self, options, hospital_id=None):
        read_only_cache = {}

        def blocked(appointment):
            hospital_id = appointment.branch.hospital_id if appointment.branch_id else None
            if hospital_id not in read_only_cache:
                read_only_cache[hospital_id] = hospital_id is None or hospital_is_read_only(hospital_id)
            return read_only_cache[hospital_id]

        now = timezone.localtime()
        horizon = now + timedelta(hours=options["hours"])
        candidates = Appointment.objects.filter(
            status__in=ACTIVE_APPOINTMENT_STATUSES, date__gte=now.date(), date__lte=horizon.date()
        ).select_related("patient", "doctor__user", "branch")
        if hospital_id is not None:
            candidates = candidates.filter(branch__hospital_id=hospital_id)
        sent = failed = skipped = 0
        language = getattr(settings, "MCMS_REMINDER_LANGUAGE", "ar")
        for appointment in candidates:
            if blocked(appointment):
                skipped += 1  # مستشفى بلا اشتراك فعّال (أو بلا مستشفى محدد): لا رسائل ولا كتابة
                continue
            starts = timezone.make_aware(datetime.combine(appointment.date, appointment.start_time))
            if not (now <= starts <= horizon):
                continue
            existing = AppointmentReminder.objects.filter(appointment=appointment, kind=KIND).first()
            if existing and (existing.status != AppointmentReminder.Status.FAILED or existing.attempts >= MAX_ATTEMPTS):
                skipped += 1
                continue
            phone = (appointment.patient.phone or "").strip()
            if not phone:
                skipped += 1
                continue
            with translation.override(language):
                message = _("تذكير: لديك موعد في مركزنا الطبي مع %(doctor)s بتاريخ %(date)s الساعة %(time)s.") % {
                    "doctor": appointment.doctor, "date": appointment.date, "time": appointment.start_time.strftime("%H:%M")}
            if options["dry_run"]:
                self.stdout.write(f"[dry-run] {phone}: {message}")
                continue
            try:
                status, error = reminder_backends.send(phone, message), ""
            except reminder_backends.ReminderError as exc:
                status, error = AppointmentReminder.Status.FAILED, str(exc)[:255]
            if existing:
                existing.status, existing.error, existing.phone = status, error, phone
                existing.attempts += 1
                existing.save(update_fields=["status", "error", "phone", "attempts"])
            else:
                AppointmentReminder.objects.create(appointment=appointment, kind=KIND, status=status, phone=phone, error=error)
            if status == AppointmentReminder.Status.FAILED:
                failed += 1
            else:
                sent += 1
        self.stdout.write(f"sent_or_logged={sent} failed={failed} skipped={skipped}")
