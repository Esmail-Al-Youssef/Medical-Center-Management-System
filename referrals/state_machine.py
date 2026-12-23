"""
تطبيق فعلي لآلة حالات التحويل الطبي.

هذا الملف هو المكان الوحيد في المشروع الذي يُسمَح فيه بتغيير
`Referral.status` فعلياً (عبر دالة transition() أدناه) — أي كود آخر
(views.py) يجب أن يستدعي هذه الدالة بدل تعيين `referral.status = ...`
مباشرة، وإلا فقد تغيير الحالة توثيقه في ReferralStatusHistory وتحقق
الصلاحية المطلوب. هذا قرار تصميمي متعمد: نقطة دخول واحدة إلزامية
لكل تغيير حالة، تطبيقاً حرفياً لقاعدة "لا تكتفِ بتغيير قيمة الحالة
دون التحقق من قواعد العمل" (docs/ARCHITECTURE.md).
"""
from django.utils.translation import gettext as _
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import UserRole
from medical_records.models import AuditLog
from notifications.models import NotificationType
from notifications.services import create_notification

from .models import REFERRAL_TRANSITIONS, Referral, ReferralStatus, ReferralStatusHistory


class ReferralTransitionError(ValidationError):
    """استثناء مخصص لانتقال غير مسموح به في آلة الحالات، يرث من
    ValidationError لتوافقه مع نمط معالجة الأخطاء القياسي في Django
    (يمكن عرضه مباشرة كخطأ فورم لاحقاً عند الحاجة)."""


# من يملك صلاحية تنفيذ كل انتقال، حسب الجدول المعتمد في
# docs/ARCHITECTURE.md. المفتاح (from_status, to_status)،
# والقيمة دالة تتحقق: هل المستخدم المعطى هو الطرف الصحيح لهذا
# التحويل تحديداً (الطبيب المحوِّل أم المستقبِل أم أي مخوَّل آخر)؟
def _is_referring_doctor(referral, user):
    return getattr(user, "role", None) == UserRole.DOCTOR and hasattr(user, "doctor_profile") and referral.referring_doctor_id == user.doctor_profile.id


def _is_target_doctor(referral, user):
    if getattr(user, "role", None) != UserRole.DOCTOR or not hasattr(user, "doctor_profile"):
        return False
    doctor = user.doctor_profile
    if referral.target_doctor_id:
        return referral.target_doctor_id == doctor.id
    # إذا أُرسل التحويل إلى تخصص دون تسمية طبيب، يستطيع طبيب من
    # التخصص المطلوب قبوله، ويُسند إليه التحويل عند القبول.
    return doctor.specialties.filter(pk=referral.target_specialty_id).exists()


def _is_admin_or_receptionist(referral, user):
    return getattr(user, "role", None) in [UserRole.ADMIN, UserRole.RECEPTIONIST]


def _is_admin(referral, user):
    return getattr(user, "role", None) == UserRole.ADMIN


TRANSITION_PERMISSIONS = {
    (ReferralStatus.DRAFT, ReferralStatus.SENT): _is_referring_doctor,
    (ReferralStatus.DRAFT, ReferralStatus.CANCELLED): lambda r, u: _is_referring_doctor(r, u) or _is_admin(r, u),
    (ReferralStatus.SENT, ReferralStatus.ACCEPTED): _is_target_doctor,
    (ReferralStatus.SENT, ReferralStatus.DECLINED): _is_target_doctor,
    (ReferralStatus.SENT, ReferralStatus.NEEDS_INFORMATION): _is_target_doctor,
    (ReferralStatus.SENT, ReferralStatus.CANCELLED): lambda r, u: _is_referring_doctor(r, u) or _is_admin(r, u),
    (ReferralStatus.NEEDS_INFORMATION, ReferralStatus.SENT): _is_referring_doctor,
    (ReferralStatus.ACCEPTED, ReferralStatus.SCHEDULED): lambda r, u: _is_target_doctor(r, u) or _is_admin_or_receptionist(r, u),
    (ReferralStatus.ACCEPTED, ReferralStatus.CANCELLED): lambda r, u: _is_referring_doctor(r, u) or _is_admin(r, u),
    (ReferralStatus.SCHEDULED, ReferralStatus.IN_PROGRESS): _is_target_doctor,
    (ReferralStatus.SCHEDULED, ReferralStatus.CANCELLED): lambda r, u: _is_referring_doctor(r, u) or _is_admin(r, u),
    (ReferralStatus.IN_PROGRESS, ReferralStatus.COMPLETED): _is_target_doctor,
    (ReferralStatus.COMPLETED, ReferralStatus.CLOSED): lambda r, u: _is_target_doctor(r, u) or _is_referring_doctor(r, u),
}


@transaction.atomic
def transition(*, referral: Referral, to_status: str, user, note: str = "", updates=None):
    """
    نقطة الدخول الوحيدة المعتمدة لتغيير حالة تحويل. تتحقق بالترتيب:
    (1) هل الانتقال من الحالة الحالية إلى to_status مسموح أصلاً وفق
        REFERRAL_TRANSITIONS (models.py، الدورة 51)؟
    (2) هل المستخدم المنفِّذ مخوَّل لهذا الانتقال تحديداً وفق
        TRANSITION_PERMISSIONS أعلاه؟
    (3) شروط إضافية خاصة بحالات بعينها (مثل: DECLINED يتطلب
        decline_reason فعلياً وليس فارغاً — "رفض التحويل مع تسجيل
        السبب" من docs/ARCHITECTURE.md).
    ثم تُنفِّذ التغيير فعلياً وتُسجِّل ReferralStatusHistory، كل ذلك
    ضمن معاملة واحدة (كلاهما ينجح معاً أو يفشلان معاً).
    """
    # قفل الصف وإعادة قراءته داخل المعاملة يمنع انتقالين متزامنين
    # من الحالة نفسها اعتماداً على نسخة قديمة من السجل.
    locked_referral = Referral.objects.select_for_update().get(pk=referral.pk)
    allowed_updates = {"decline_reason", "additional_info_request", "return_report", "resulting_appointment"}
    for field, value in (updates or {}).items():
        if field not in allowed_updates:
            raise ValidationError(_("حقل تحديث غير مسموح ضمن انتقال التحويل: %(field)s") % {"field": field})
        setattr(locked_referral, field, value)
    referral = locked_referral
    from_status = referral.status
    allowed_next = REFERRAL_TRANSITIONS.get(from_status, [])

    if to_status not in allowed_next:
        raise ReferralTransitionError(
            _("لا يمكن الانتقال من الحالة '%(status)s' إلى '%(to_status)s' — غير مسموح وفق قواعد العمل.") % {"status": referral.get_status_display(), "to_status": dict(ReferralStatus.choices).get(to_status, to_status)}
        )

    permission_check = TRANSITION_PERMISSIONS.get((from_status, to_status))
    if permission_check is None or not permission_check(referral, user):
        raise PermissionDenied(_("لا تملك صلاحية تنفيذ هذا الانتقال في حالة هذا التحويل تحديداً."))

    if to_status == ReferralStatus.DECLINED and not referral.decline_reason:
        raise ReferralTransitionError(_("يجب تسجيل سبب الرفض قبل رفض التحويل."))
    if to_status == ReferralStatus.COMPLETED and not referral.return_report.strip():
        raise ReferralTransitionError(_("يجب كتابة تقرير العودة للطبيب المحوِّل قبل إكمال التحويل."))

    if to_status == ReferralStatus.ACCEPTED and referral.target_doctor_id is None:
        referral.target_doctor = user.doctor_profile
    referral.status = to_status
    if to_status == ReferralStatus.SENT and not referral.sent_at:
        referral.sent_at = timezone.now()
    referral.save()

    ReferralStatusHistory.objects.create(
        referral=referral,
        from_status=from_status,
        to_status=to_status,
        changed_by=user,
        note=note,
    )
    AuditLog.objects.create(
        model_name="Referral", object_id=str(referral.pk),
        action=AuditLog.Action.UPDATE, performed_by=user,
        details=f"تغيير حالة التحويل من {from_status} إلى {to_status}.",
    )

    # إشعار الطرف الآخر داخل النظام فقط؛ لا يوجد إرسال بريد أو SMS هنا.
    actor_doctor_id = getattr(getattr(user, "doctor_profile", None), "id", None)
    recipients = []
    if actor_doctor_id == referral.referring_doctor_id:
        if referral.target_doctor_id:
            recipients = [referral.target_doctor.user]
        else:
            recipients = [doctor.user for doctor in referral.target_specialty.doctors.select_related("user").all()]
    elif actor_doctor_id and actor_doctor_id == referral.target_doctor_id:
        recipients = [referral.referring_doctor.user]
    elif referral.target_doctor_id:
        recipients = [referral.target_doctor.user, referral.referring_doctor.user]
    else:
        recipients = [referral.referring_doctor.user]

    notified_user_ids = set()
    for recipient in recipients:
        if recipient.pk == user.pk or recipient.pk in notified_user_ids:
            continue
        notified_user_ids.add(recipient.pk)
        create_notification(
            user=recipient, notification_type=NotificationType.REFERRAL,
            message=_("تم تحديث حالة التحويل رقم %(referral_id)s إلى: %(status)s.") % {"referral_id": referral.pk, "status": referral.get_status_display()},
            related_object=referral,
        )
    return referral
