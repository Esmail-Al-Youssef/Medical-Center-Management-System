"""مساعد تدقيق مركزي (best-effort: فشل التسجيل لا يكسر الطلب لكنه يُسجَّل في logger).
القواعد: لا بيانات طبية كاملة ولا أسرار في details؛ مستخدم/وقت/إجراء/هدف/نتيجة فقط."""
import logging

logger = logging.getLogger("mcms.security")


def _ip(request):
    meta = getattr(request, "META", {}) or {}
    return (meta.get("REMOTE_ADDR") or None) if meta else None


def audit(request, *, model_name, object_id="", action="VIEW", outcome="OK", details="", hospital=None, branch=None):
    try:
        from django.db import transaction
        from medical_records.models import AuditLog

        user = getattr(request, "user", None)
        user = user if getattr(user, "is_authenticated", False) else None
        with transaction.atomic():
            AuditLog.objects.create(
                model_name=model_name[:100], object_id=str(object_id)[:50], action=action, outcome=outcome, performed_by=user,
                ip_address=_ip(request), details=(details or "")[:500], hospital=hospital, branch=branch,
            )
    except Exception:  # noqa: BLE001
        logger.exception("audit_write_failed model=%s", model_name)


def audit_denied(request, kind, detail=""):
    audit(request, model_name="AccessDenied", object_id=getattr(getattr(request, "user", None), "pk", "") or "",
          action="VIEW", outcome="DENIED", details=f"{kind}: {request.path} {detail}".strip())
