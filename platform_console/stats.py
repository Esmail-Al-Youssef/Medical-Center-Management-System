"""إحصاءات لوحة مالك المنصة: تجميع للقراءة فقط، كل استعلام مقيّد صراحةً بمستشفى (لا بيانات سريرية تفصيلية)."""
from decimal import Decimal

from django.db.models import Count, Sum

from core.branches import unscoped
from core.models import Branch


def _by_hospital(model, path):
    """عدّاد لكل مستشفى: {hospital_id: count} عبر مسار الفرع."""
    rows = model.objects.values(path).annotate(n=Count("pk"))
    return {r[path]: r["n"] for r in rows if r[path] is not None}


def hospital_counts():
    """أعداد لكل مستشفى (للقائمة) باستعلام تجميعي واحد لكل جدول."""
    from accounts.models import User
    from appointments.models import Appointment
    from patients.models import Patient
    from tenancy.models import HospitalMembership

    with unscoped():
        return {
            "branches": {r["hospital_id"]: r["n"] for r in Branch.objects.filter(is_active=True).values("hospital_id").annotate(n=Count("pk"))},
            "staff": {r["hospital_id"]: r["n"] for r in HospitalMembership.objects.filter(user__is_active=True).values("hospital_id").annotate(n=Count("pk"))},
            "patients": _by_hospital(Patient, "branch__hospital_id"),
            "appointments": _by_hospital(Appointment, "branch__hospital_id"),
            "doctors": {
                r["hospital_membership__hospital_id"]: r["n"]
                for r in User.objects.filter(role="DOCTOR", is_active=True, hospital_membership__isnull=False)
                .values("hospital_membership__hospital_id").annotate(n=Count("pk"))
            },
        }


def platform_totals(rows):
    """مجاميع المنصة من بيانات حقيقية."""
    from billing.models import Payment
    from laboratory.models import LabOrder
    from pharmacy.models import Prescription
    from radiology.models import RadiologyOrder

    with unscoped():
        revenue = Payment.objects.filter(is_voided=False).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")
        return {
            "revenue": revenue,
            "lab_orders": LabOrder.objects.count(),
            "radiology_orders": RadiologyOrder.objects.count(),
            "prescriptions": Prescription.objects.count(),
        }
