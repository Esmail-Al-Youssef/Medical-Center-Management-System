"""إرسال Webhooks موقَّعة (HMAC-SHA256) مع إعادة محاولة وحماية من SSRF."""
import hashlib
import hmac
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import WebhookDelivery, WebhookEndpoint

MAX_ATTEMPTS = 6
BACKOFF_MINUTES = [1, 5, 15, 60, 180, 720]


def enqueue(event, payload, hospital_id=None):
    """يسجّل التسليمات بعد نجاح المعاملة الأصلية (لا يرسل شيئاً هنا). مع تعدد المستشفيات: لنقاط مستشفى الحدث فقط."""
    from core.branches import get_hospital

    hospital_id = hospital_id or getattr(get_hospital(), "pk", None)
    body = {"event": event, "occurred_at": timezone.now().isoformat(), "data": payload}

    def _create():
        endpoints = WebhookEndpoint.objects.filter(is_active=True)
        # لنقاط مستشفى الحدث فقط دائماً؛ بلا مستشفى معروف ⇐ لا إرسال (Fail Closed)
        endpoints = endpoints.filter(hospital_id=hospital_id) if hospital_id else endpoints.none()
        for endpoint in endpoints:
            if endpoint.wants(event):
                WebhookDelivery.objects.create(endpoint=endpoint, event=event, payload=body, next_attempt_at=timezone.now())

    transaction.on_commit(_create)


def _is_public_host(host):
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def validate_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" and not (settings.DEBUG and parsed.scheme == "http"):
        return "العنوان يجب أن يكون https"
    if not parsed.hostname:
        return "عنوان غير صالح"
    if not settings.DEBUG and not _is_public_host(parsed.hostname):
        return "العنوان يشير إلى شبكة داخلية (محظور)"
    return ""


def deliver(delivery):
    """محاولة واحدة؛ يحدّث الحالة ويجدول إعادة المحاولة."""
    endpoint = delivery.endpoint
    delivery.attempts += 1
    error = validate_url(endpoint.url)
    if not error:
        body = json.dumps(delivery.payload, ensure_ascii=False, separators=(",", ":")).encode()
        signature = hmac.new(endpoint.secret.encode(), body, hashlib.sha256).hexdigest()
        request = urllib.request.Request(endpoint.url, data=body, method="POST", headers={
            "Content-Type": "application/json", "User-Agent": "MCMS-Webhook/1.0",
            "X-MCMS-Event": delivery.event, "X-MCMS-Signature": f"sha256={signature}",
        })
        try:
            with urllib.request.urlopen(request, timeout=8) as response:  # noqa: S310 - المخطط مفحوص أعلاه
                if 200 <= response.status < 300:
                    delivery.status, delivery.delivered_at, delivery.last_error = WebhookDelivery.Status.SENT, timezone.now(), ""
                    delivery.next_attempt_at = None
                    delivery.save()
                    return True
                error = f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            error = f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001
            error = str(exc)[:200]
    delivery.last_error = error[:300]
    if delivery.attempts >= MAX_ATTEMPTS:
        delivery.status, delivery.next_attempt_at = WebhookDelivery.Status.FAILED, None
    else:
        delivery.next_attempt_at = timezone.now() + timedelta(minutes=BACKOFF_MINUTES[min(delivery.attempts, len(BACKOFF_MINUTES)) - 1])
    delivery.save()
    return False
