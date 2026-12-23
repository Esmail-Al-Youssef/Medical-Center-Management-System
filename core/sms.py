"""إرسال الرسائل النصية (SMS) عبر مزوّد قابل للضبط من .env.

SMS_BACKEND: disabled (الافتراضي، يفشل بأمان) | http (مزوّد عبر HTTP JSON) | console (للتطوير فقط، يتطلب DEBUG) | locmem (للاختبارات).
لا تُكتب الرموز في أي سجل في الإنتاج."""
import json
import logging
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)
outbox = []  # يُستخدم فقط مع SMS_BACKEND=locmem في الاختبارات


def is_enabled():
    return bool(getattr(settings, "SMS_ENABLED", False))


def normalize_key(raw):
    """مفتاح المقارنة: الأرقام بدون رمز الدولة 963 ولا الصفر الأول."""
    table = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    text = str(raw or "").translate(table).strip()
    international = text.startswith("+") or text.startswith("00")
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("963"):
        digits = digits[3:]
    elif not international:
        digits = digits.lstrip("0") if digits.startswith("0") else digits
    else:
        return digits
    return digits.lstrip("0")


def to_msisdn(raw):
    """الصيغة الدولية للإرسال (بدون +). الأرقام المحلية تعتبر سورية."""
    text = str(raw or "").strip()
    key = normalize_key(text)
    if text.startswith("+") or text.startswith("00"):
        digits = "".join(ch for ch in text if ch.isdigit())
        return digits[2:] if digits.startswith("00") else digits
    return "963" + key


def send_sms(phone, text):
    """يرسل رسالة؛ يعيد True عند النجاح. أي خطأ يعيد False ولا يكشف المحتوى."""
    if not is_enabled():
        return False
    backend = getattr(settings, "SMS_BACKEND", "disabled")
    to = to_msisdn(phone)
    if len(to) < 9:
        return False
    try:
        if backend == "locmem":
            outbox.append({"to": to, "text": text})
            return True
        if backend == "console":
            if not settings.DEBUG:
                return False
            print(f"[SMS dev] to={to} text={text}")  # noqa: T201
            return True
        if backend == "http":
            body = {
                settings.SMS_FIELD_TO: to,
                settings.SMS_FIELD_TEXT: text,
            }
            if settings.SMS_SENDER:
                body[settings.SMS_FIELD_SENDER] = settings.SMS_SENDER
            if not settings.SMS_API_URL.lower().startswith("https://"):
                return False
            headers = {"Content-Type": "application/json"}
            if settings.SMS_API_KEY:
                headers["Authorization"] = "Bearer " + settings.SMS_API_KEY
            request = urllib.request.Request(
                settings.SMS_API_URL, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
            )
            with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
                return 200 <= response.status < 300
    except Exception:
        logger.warning("SMS send failed (backend=%s)", backend)
    return False
