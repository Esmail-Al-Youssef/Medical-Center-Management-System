"""قنوات إرسال تذكير الموعد للمريض. اختيار القناة: MCMS_REMINDER_BACKEND في .env

- console (الافتراضي): يكتب الرسالة في السجل فقط ولا يرسل شيئاً (للتجربة). يُسجَّل التذكير بحالة LOGGED.
- webhook: يرسل POST JSON {"to": "<هاتف>", "message": "<نص>"} إلى MCMS_REMINDER_WEBHOOK_URL
  (اختيارياً Authorization: Bearer MCMS_REMINDER_WEBHOOK_TOKEN). اربطه بأي بوابة SMS/واتساب (Twilio، Vonage، بوابة محلية، n8n...).
  النجاح = رمز HTTP من 200 إلى 299؛ غير ذلك يُسجَّل فشلاً ويُعاد المحاولة (حتى 3 مرات).
"""
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)


class ReminderError(Exception):
    pass


def send_console(phone, message):
    logger.info("[reminder:console] to=%s message=%s", phone, message)
    return "LOGGED"


def send_webhook(phone, message):
    url = getattr(settings, "MCMS_REMINDER_WEBHOOK_URL", "")
    if not url.startswith(("https://", "http://")):
        raise ReminderError("MCMS_REMINDER_WEBHOOK_URL is not configured")
    headers = {"Content-Type": "application/json"}
    token = getattr(settings, "MCMS_REMINDER_WEBHOOK_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        url, data=json.dumps({"to": phone, "message": message}).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - المسار من إعدادات المدير
            if not 200 <= response.status < 300:
                raise ReminderError(f"HTTP {response.status}")
    except (urllib.error.URLError, OSError) as exc:
        raise ReminderError(str(exc)[:200]) from exc
    return "SENT"


BACKENDS = {"console": send_console, "webhook": send_webhook}


def send(phone, message):
    """يعيد حالة التذكير ("SENT" أو "LOGGED") أو يرفع ReminderError."""
    name = getattr(settings, "MCMS_REMINDER_BACKEND", "console")
    backend = BACKENDS.get(name)
    if backend is None:
        raise ReminderError(f"unknown MCMS_REMINDER_BACKEND: {name}")
    return backend(phone, message)
