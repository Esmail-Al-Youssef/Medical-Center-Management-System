"""تسجيل أحداث الدخول في logger باسم mcms.security (يظهر في سجل الحاوية)؛ لا كلمات مرور ولا رموز."""
import logging

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

logger = logging.getLogger("mcms.security")


def _ip(request):
    if request is None:
        return "-"
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (forwarded.split(",")[-1].strip() if forwarded else request.META.get("REMOTE_ADDR", "-")) or "-"


@receiver(user_login_failed, dispatch_uid="mcms_login_failed")
def _failed(sender, credentials, request=None, **kwargs):
    logger.warning("login_failed username=%s ip=%s", str((credentials or {}).get("username", ""))[:150], _ip(request))


@receiver(user_logged_in, dispatch_uid="mcms_login_ok")
def _ok(sender, request, user, **kwargs):
    logger.info("login_ok user=%s role=%s ip=%s", user.get_username(), getattr(user, "role", "-"), _ip(request))


@receiver(user_logged_out, dispatch_uid="mcms_logout")
def _out(sender, request, user, **kwargs):
    if user is not None:
        logger.info("logout user=%s ip=%s", user.get_username(), _ip(request))
