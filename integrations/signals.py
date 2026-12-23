"""أحداث التكامل: تُحمَّل بياناتها دنيا (معرّفات والرقم الطبي) دون أي بيانات سريرية."""
from django.db.models.signals import post_save

from . import webhooks


def _appointment_payload(a):
    return {"id": a.pk, "medical_number": a.patient.medical_number, "doctor_id": a.doctor_id, "clinic_id": a.clinic_id,
            "date": a.date.isoformat(), "start_time": a.start_time.strftime("%H:%M"), "status": a.status}


def _hid(obj):
    branch = getattr(obj, "branch", None)
    return getattr(branch, "hospital_id", None)


def appointment_saved(sender, instance, created, **kwargs):
    from appointments.models import AppointmentStatus
    if created:
        webhooks.enqueue("appointment.created", _appointment_payload(instance), _hid(instance))
    elif instance.status == AppointmentStatus.CANCELLED and getattr(instance, "_mc_old_status", None) not in (None, AppointmentStatus.CANCELLED):
        webhooks.enqueue("appointment.cancelled", _appointment_payload(instance), _hid(instance))


def payment_saved(sender, instance, created, **kwargs):
    if created:
        webhooks.enqueue("payment.recorded", {
            "id": instance.pk, "invoice_id": instance.invoice_id, "medical_number": instance.invoice.patient.medical_number,
            "amount": str(instance.amount), "method": instance.method}, _hid(instance.invoice))


def connect():
    post_save.connect(appointment_saved, sender="appointments.Appointment", dispatch_uid="mc_wh_appt")
    post_save.connect(payment_saved, sender="billing.Payment", dispatch_uid="mc_wh_payment")
