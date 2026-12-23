"""واجهة برمجية للقراءة فقط بمفاتيح Bearer: /api/v1/…"""
import datetime
import functools

from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .models import ApiKey

RATE_PER_MINUTE = 120
MAX_PAGE = 200


def api_endpoint(scope=None):
    def decorator(view):
        @csrf_exempt
        @never_cache
        @require_GET
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            header = request.META.get("HTTP_AUTHORIZATION", "")
            raw = header[7:].strip() if header.lower().startswith("bearer ") else ""
            key = ApiKey.authenticate(raw)
            if key is None:
                response = JsonResponse({"error": "unauthorized"}, status=401)
                response["WWW-Authenticate"] = "Bearer"
                return response
            if key.hospital_id is None:
                return JsonResponse({"error": "forbidden", "detail": "key_has_no_hospital"}, status=403)
            request.api_hospital_id = key.hospital_id
            if scope and not key.has_scope(scope):
                return JsonResponse({"error": "forbidden", "required_scope": scope}, status=403)
            bucket = f"api-rate:{key.pk}:{timezone.now():%Y%m%d%H%M}"
            cache.add(bucket, 0, 70)
            try:
                count = cache.incr(bucket)
            except ValueError:
                count = 1
            if count > RATE_PER_MINUTE:
                return JsonResponse({"error": "rate_limited"}, status=429)
            if not key.last_used_at or timezone.now() - key.last_used_at > datetime.timedelta(minutes=5):
                ApiKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


@api_endpoint()
def ping(request):
    return JsonResponse({"status": "ok", "version": "v1"})


def _date(value, default):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


@api_endpoint("appointments:read")
def appointments(request):
    from appointments.models import Appointment
    today = timezone.localdate()
    start = _date(request.GET.get("from"), today)
    end = _date(request.GET.get("to"), start + datetime.timedelta(days=7))
    if (end - start).days > 92:
        end = start + datetime.timedelta(days=92)
    rows = Appointment.objects.filter(branch__hospital_id=request.api_hospital_id, date__gte=start, date__lte=end).select_related("patient", "doctor__user", "clinic")
    status = request.GET.get("status")
    if status:
        rows = rows.filter(status=status)
    data = [{"id": a.pk, "medical_number": a.patient.medical_number, "doctor": str(a.doctor), "clinic": a.clinic.name,
             "date": a.date.isoformat(), "start_time": a.start_time.strftime("%H:%M"), "end_time": a.end_time.strftime("%H:%M"),
             "status": a.status} for a in rows.order_by("date", "start_time")[:MAX_PAGE]]
    return JsonResponse({"count": len(data), "from": start.isoformat(), "to": end.isoformat(), "results": data})


@api_endpoint("patients:read")
def patients(request):
    from patients.models import Patient
    medical_number = (request.GET.get("medical_number") or "").strip()
    if not medical_number:
        return JsonResponse({"error": "medical_number is required"}, status=400)
    patient = Patient.objects.filter(hospital_id=request.api_hospital_id, medical_number=medical_number).first()
    if patient is None:
        return JsonResponse({"error": "not_found"}, status=404)
    from medical_records.models import AuditLog

    AuditLog.objects.create(model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.VIEW,
                            hospital_id=request.api_hospital_id, details="قراءة عبر مفتاح API")
    return JsonResponse({"medical_number": patient.medical_number, "full_name": patient.full_name,
                         "birth_date": patient.birth_date.isoformat(), "gender": patient.gender, "phone": patient.phone})
