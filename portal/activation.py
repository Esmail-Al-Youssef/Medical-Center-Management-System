"""تفعيل حساب بوابة المريض برمز لمرة واحدة. أخطاء موحّدة عمداً كي لا يُكشف وجود مريض أو رقم وطني."""
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.models import UserRole
from medical_records.models import AuditLog
from patients.forms import normalize_national_id
from patients.models import Patient

from .models import PortalActivationCode

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # بلا O/0/I/1 لتفادي الالتباس عند القراءة من الورقة
CODE_LENGTH = 8
VALID_DAYS = 7
MAX_FAILED = 5


class ActivationError(Exception):
    """رسالة موحّدة للمريض: بيانات أو رمز غير صالح."""


def normalize_code(code):
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def _hash(patient_id, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{patient_id}:{normalize_code(code)}".encode(), hashlib.sha256).hexdigest()


def format_code(raw):
    return f"{raw[:4]}-{raw[4:]}"


@transaction.atomic
def issue_code(patient, created_by):
    """يُصدر رمزاً جديداً ويُبطل أي رمز سابق غير مستخدم. يُعاد النص الصريح مرة واحدة فقط."""
    now = timezone.now()
    PortalActivationCode.objects.filter(patient=patient, used_at__isnull=True, expires_at__gt=now).update(expires_at=now)
    raw = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    PortalActivationCode.objects.create(
        patient=patient, code_hash=_hash(patient.pk, raw), created_by=created_by, expires_at=now + timedelta(days=VALID_DAYS)
    )
    AuditLog.objects.create(
        model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
        performed_by=created_by, details=_("إصدار رمز تفعيل لبوابة المريض"),
    )
    return format_code(raw)


SMS_VALID_MINUTES = 10


def request_sms_code(identifier):
    """التفعيل الذاتي: يرسل رمزاً من 6 أرقام برسالة نصية إلى هاتف المريض المسجّل بملفه.

    يعيد True فقط إذا أُرسلت الرسالة فعلاً؛ الواجهة تعرض ردّاً موحّداً دائماً."""
    from core import sms

    if not sms.is_enabled():
        return False
    patient = find_patient(identifier)
    if patient is None or patient.user_id or not (patient.phone or "").strip():
        return False
    now = timezone.now()
    with transaction.atomic():
        patient = Patient.objects.select_for_update().get(pk=patient.pk)
        recent = PortalActivationCode.objects.filter(patient=patient, created_at__gte=now - timedelta(minutes=15))
        if recent.filter(created_at__gte=now - timedelta(seconds=60)).exists() or recent.count() >= 3:
            return False
        PortalActivationCode.objects.filter(patient=patient, used_at__isnull=True, expires_at__gt=now).update(expires_at=now)
        raw = f"{secrets.randbelow(1_000_000):06d}"
        record = PortalActivationCode.objects.create(
            patient=patient, code_hash=_hash(patient.pk, raw), created_by=None,
            expires_at=now + timedelta(minutes=SMS_VALID_MINUTES),
        )
    text = _("رمز تفعيل حسابك في بوابة المريض: %(code)s (صالح %(m)d دقائق). لا تشاركه مع أحد.") % {"code": raw, "m": SMS_VALID_MINUTES}
    if sms.send_sms(patient.phone, text):
        AuditLog.objects.create(
            model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
            performed_by=None, details=_("إرسال رمز تفعيل البوابة برسالة نصية"),
        )
        return True
    PortalActivationCode.objects.filter(pk=record.pk).update(expires_at=now)
    return False


def find_patient(identifier):
    """مريض بالرقم الوطني أو الرقم الطبي (مطابقة دقيقة)."""
    identifier = (identifier or "").strip()
    if not identifier:
        return None
    nid = normalize_national_id(identifier)
    patient = None
    if nid.isdigit():
        matches = list(Patient.objects.filter(national_id=nid)[:2])
        # نفس الرقم الوطني في أكثر من مستشفى: لا نخمّن أي ملف (Fail Closed)؛ يفعّل المريض برقمه الطبي.
        patient = matches[0] if len(matches) == 1 else None
    return patient or Patient.objects.filter(medical_number__iexact=identifier).first()


def _unique_username(patient):
    base = re.sub(r"[^a-z0-9._-]", "", f"p{patient.medical_number or patient.pk}".lower()) or f"p{patient.pk}"
    User = get_user_model()
    username = base
    while User.objects.filter(username__iexact=username).exists():
        username = f"{base}-{secrets.token_hex(2)}"
    return username


class _BadCode(Exception):
    def __init__(self, record_pk):
        self.record_pk = record_pk


def redeem(identifier, code, password):
    """يفعّل الحساب. يرفع ActivationError برسالة موحّدة لأي فشل، أو ValidationError لكلمة مرور ضعيفة.

    عدّاد المحاولات الفاشلة يُحفظ خارج المعاملة كي لا يُتراجع عنه عند رفع الاستثناء."""
    try:
        with transaction.atomic():
            return _redeem(identifier, code, password)
    except _BadCode as exc:
        from django.db.models import F

        PortalActivationCode.objects.filter(pk=exc.record_pk).update(failed_attempts=F("failed_attempts") + 1)
        raise ActivationError(_("البيانات أو الرمز غير صحيحة أو منتهية. راجع الاستقبال لإصدار رمز جديد."))


def _redeem(identifier, code, password):
    generic = ActivationError(_("البيانات أو الرمز غير صحيحة أو منتهية. راجع الاستقبال لإصدار رمز جديد."))
    patient = find_patient(identifier)
    if patient is None or patient.user_id:
        raise generic
    record = (
        PortalActivationCode.objects.select_for_update()
        .filter(patient=patient, used_at__isnull=True, expires_at__gt=timezone.now())
        .order_by("-created_at")
        .first()
    )
    if record is None or record.failed_attempts >= MAX_FAILED:
        raise generic
    if not hmac.compare_digest(record.code_hash, _hash(patient.pk, code)):
        raise _BadCode(record.pk)
    User = get_user_model()
    validate_password(password, user=User(username=patient.medical_number or "", first_name=patient.full_name[:150]))
    user = User.objects.create_user(
        _unique_username(patient), password=password, role=UserRole.PATIENT, first_name=patient.full_name[:150]
    )
    patient.user = user
    patient.save(update_fields=["user"])
    record.used_at = timezone.now()
    record.save(update_fields=["used_at"])
    AuditLog.objects.create(
        model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
        performed_by=None, details=_("تفعيل حساب بوابة المريض برمز التفعيل"),
    )
    return user
