"""خدمات إدارة كلمات المرور لمدير النظام (منطق فقط، بلا عرض).

قواعد ثابتة:
- لا تُخزَّن كلمات المرور ولا قيم التجزئة ولا الكلمات المؤقتة في سجل التدقيق.
- كل إجراء حساس يتطلب إعادة إدخال كلمة مرور المدير، ويُحدّ عدد المحاولات الفاشلة.
- المدير لا يدير حسابه بنفسه من هنا (يستخدم صفحة تغيير كلمة المرور).
- حسابات Django الإدارية (is_staff/is_superuser) لا يديرها إلا superuser.
"""
from __future__ import annotations

import secrets
from datetime import timedelta

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth import password_validation
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from .models import PasswordAdminEvent, User, UserRole
from .security import get_password_reset_client_ip

Action = PasswordAdminEvent.Action

THROTTLE_WINDOW = timedelta(minutes=15)
MAX_FAILED_REAUTH = 5
MAX_SUCCESS_ACTIONS = 20
TEMP_PASSWORD_LENGTH = 14

SUCCESS_ACTIONS = (
    Action.SET_PASSWORD,
    Action.GENERATE_PASSWORD,
    Action.FORCE_CHANGE_ON,
    Action.FORCE_CHANGE_OFF,
    Action.END_SESSIONS,
)

# بلا أحرف ملتبسة (0/O، 1/l/I) لتسهيل قراءة الكلمة المؤقتة من الشاشة.
_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_LOWER = "abcdefghijkmnopqrstuvwxyz"
_DIGITS = "23456789"
_SYMBOLS = "!@#$%&*?"


def manageable_users(actor):
    """حسابات الطاقم التي يحق لهذا المدير رؤيتها وإدارتها."""
    from core.branches import allowed_branches, user_is_branch_manager

    queryset = User.objects.exclude(role=UserRole.PATIENT).filter(deleted_at__isnull=True)
    if user_is_branch_manager(actor):
        # مدير الفرع: موظفو فرعه فقط، بلا مدير نظام ولا مدراء فروع (ولا نفسه)
        ids = [b.pk for b in allowed_branches(actor)]
        return (queryset.filter(branches__in=ids).exclude(role=UserRole.ADMIN).exclude(pk=actor.pk)
                .exclude(Q(is_superuser=True) | Q(is_staff=True)).distinct())
    if not getattr(actor, "is_superuser", False):
        queryset = queryset.exclude(Q(is_superuser=True) | Q(is_staff=True))
    return queryset


def can_manage(actor, target) -> bool:
    from core.branches import allowed_branches, user_is_branch_manager

    if target.role == UserRole.PATIENT:
        return False
    if user_is_branch_manager(actor):
        ids = {b.pk for b in allowed_branches(actor)}
        return (target.role != UserRole.ADMIN and not target.is_superuser and not target.is_staff
                and target.pk != actor.pk and target.branches.filter(pk__in=ids).exists())
    if (target.is_superuser or target.is_staff) and not getattr(actor, "is_superuser", False):
        return False
    return True


def client_ip(request):
    return get_password_reset_client_ip(request) or None


def record_event(request, action, target=None, details=""):
    """يسجّل الحدث في الجدول المخصص، ويضيف قيد LogEntry لإجراءات النجاح فقط."""
    actor = request.user if request.user.is_authenticated else None
    event = PasswordAdminEvent.objects.create(
        actor=actor,
        target=target,
        actor_username=(actor.get_username() if actor else "")[:150],
        target_username=(target.get_username() if target else "")[:150],
        action=action,
        ip_address=client_ip(request),
        details=details[:255],
    )
    if actor is not None and target is not None and action in SUCCESS_ACTIONS:
        LogEntry.objects.log_actions(
            user_id=actor.pk,
            queryset=User.objects.filter(pk=target.pk),
            action_flag=CHANGE,
            change_message=f"Password administration: {action}",
        )
    return event


def is_rate_limited(actor) -> bool:
    since = timezone.now() - THROTTLE_WINDOW
    recent = PasswordAdminEvent.objects.filter(actor=actor, created_at__gte=since)
    if recent.filter(action=Action.REAUTH_FAILED).count() >= MAX_FAILED_REAUTH:
        return True
    return recent.filter(action__in=SUCCESS_ACTIONS).count() >= MAX_SUCCESS_ACTIONS


def generate_temporary_password(user, length: int = TEMP_PASSWORD_LENGTH) -> str:
    """كلمة عشوائية آمنة تجتاز مدققات كلمات المرور الخاصة بالمشروع."""
    pool = _UPPER + _LOWER + _DIGITS + _SYMBOLS
    rng = secrets.SystemRandom()
    for _attempt in range(20):
        chars = [
            secrets.choice(_UPPER),
            secrets.choice(_LOWER),
            secrets.choice(_DIGITS),
            secrets.choice(_SYMBOLS),
        ] + [secrets.choice(pool) for _ in range(max(length, 9) - 4)]
        rng.shuffle(chars)
        candidate = "".join(chars)
        try:
            password_validation.validate_password(candidate, user)
        except ValidationError:
            continue
        return candidate
    raise RuntimeError("تعذّر توليد كلمة مرور مؤقتة صالحة.")


def apply_password(target, raw_password, must_change: bool):
    target.set_password(raw_password)
    target.must_change_password = bool(must_change)
    target.save(update_fields=["password", "must_change_password"])


def terminate_user_sessions(user) -> int:
    """يحذف جلسات المستخدم النشطة؛ يعيد عدد الجلسات المحذوفة."""
    removed = 0
    user_key = str(user.pk)
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if str(session.get_decoded().get("_auth_user_id")) == user_key:
            session.delete()
            removed += 1
    return removed
