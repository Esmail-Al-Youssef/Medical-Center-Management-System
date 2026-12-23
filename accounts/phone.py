"""البحث عن حساب برقم الهاتف (لاستعادة كلمة المرور عبر SMS)."""
from core.sms import normalize_key

from .models import User


def phone_key(raw):
    key = normalize_key(raw)
    return key if len(key) >= 7 else ""


def find_account_by_phone(raw):
    """يعيد (user, phone) إن طابق الرقم حساباً فعالاً واحداً بالضبط، وإلا (None, None).

    الرقم يُقارن بعد التطبيع (بدون 963 ولا الصفر الأول). الغموض (رقم مشترك بين حسابين) يعطي None."""
    key = phone_key(raw)
    if not key:
        return None, None
    matches = {}
    for user in User.objects.filter(is_active=True).exclude(phone_number="").only("pk", "phone_number"):
        if phone_key(user.phone_number) == key:
            matches[user.pk] = user.phone_number
    from patients.models import Patient

    for pk, phone, uid in Patient.objects.filter(user__isnull=False, user__is_active=True).values_list("pk", "phone", "user_id"):
        if phone_key(phone) == key and uid not in matches:
            matches[uid] = phone
    if len(matches) != 1:
        return None, None
    uid, phone = next(iter(matches.items()))
    return User.objects.get(pk=uid), phone


def phone_in_use(raw, exclude_pk=None):
    """هل رقم الهاتف مستخدم لحساب موظف آخر؟ (يمنع الغموض عند الاستعادة)."""
    key = phone_key(raw)
    if not key:
        return False
    qs = User.objects.exclude(phone_number="")
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return any(phone_key(p) == key for p in qs.values_list("phone_number", flat=True))
