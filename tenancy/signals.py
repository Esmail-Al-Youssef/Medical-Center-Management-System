"""
ربط المستخدمين بالمستشفيات تلقائياً وحمايتهم من التعيين عبر مستشفيات.

- مستخدم جديد: لا عضوية تلقائية (تُنشأ صراحةً). في وضع MCMS_LEGACY_COMPAT فقط (نشر قديم أحادي المستشفى) تُنشأ STAFF.
  مع أكثر من مستشفى لا نخمّن: العضوية تُنشأ صراحةً من النماذج/الخدمات، وبدونها لا يرى شيئاً.
- User.branches لا يقبل فرعاً من مستشفى آخر غير مستشفى عضوية المستخدم.
- فرع جديد يُضاف تلقائياً لمدير المستشفى الأساسي.
"""
from django.core.exceptions import ValidationError
from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver

from accounts.models import User
from core.branches import legacy_compat, user_is_branch_admin
from core.models import Branch, Hospital

from .models import HospitalMembership, MembershipRole


@receiver(post_save, sender=User, dispatch_uid="tenancy_auto_membership")
def auto_membership(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.role == "PATIENT" or user_is_branch_admin(instance):
        return
    if not legacy_compat():
        return  # الوضع الآمن: العضوية تُنشأ صراحةً فقط (لا تخمين المستشفى)
    if HospitalMembership.objects.filter(user=instance).exists():
        return
    hospitals = list(Hospital.objects.all()[:2])
    if len(hospitals) != 1:
        return
    HospitalMembership.objects.create(user=instance, hospital=hospitals[0], role=MembershipRole.STAFF)


@receiver(m2m_changed, sender=User.branches.through, dispatch_uid="tenancy_validate_branches")
def validate_user_branches(sender, instance, action, reverse, pk_set, **kwargs):
    """يحمي مساري التعيين (user.branches.add/set و branch.staff.add): لا فرع من مستشفى آخر، ولا خلط مستشفيات بلا عضوية.
    (bulk_create على جدول الربط والـ SQL الخام تحميهما triggers قاعدة البيانات: core.db_guards.)"""
    if action != "pre_add" or not pk_set:
        return
    pairs = []  # (user, branch ids الجديدة لهذا المستخدم)
    if reverse:  # branch.staff.add(user...)
        for user in User.objects.filter(pk__in=pk_set):
            pairs.append((user, {instance.pk}))
    else:
        pairs.append((instance, set(pk_set)))
    for user, new_ids in pairs:
        membership = HospitalMembership.objects.filter(user=user).first()
        existing = set(user.branches.values_list("pk", flat=True)) if user.pk else set()
        hospitals = set(Branch.objects.filter(pk__in=existing | new_ids).values_list("hospital_id", flat=True))
        if membership is not None:
            if hospitals - {membership.hospital_id}:
                raise ValidationError("لا يمكن تعيين مستخدم على فرع تابع لمستشفى آخر.")
        elif len(hospitals) > 1:
            raise ValidationError("لا يمكن تعيين مستخدم على فروع تابعة لأكثر من مستشفى.")


@receiver(pre_save, sender=HospitalMembership, dispatch_uid="tenancy_membership_consistency")
def membership_consistency(sender, instance, raw=False, **kwargs):
    """تغيير/إنشاء عضوية لا يجوز أن يترك المستخدم معيّناً على فروع مستشفى آخر."""
    if raw or not instance.user_id:
        return
    if instance.user.branches.exclude(hospital_id=instance.hospital_id).exists():
        raise ValidationError("المستخدم معيّن على فروع من مستشفى آخر؛ أزل التعيينات أولاً.")


@receiver(post_save, sender=Branch, dispatch_uid="tenancy_primary_gets_branch")
def primary_gets_new_branch(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.hospital_id is None:
        return
    primary = (
        HospitalMembership.objects.filter(hospital_id=instance.hospital_id, role=MembershipRole.PRIMARY)
        .select_related("user")
        .first()
    )
    if primary is not None:
        primary.user.branches.add(instance)


@receiver(pre_save, sender=HospitalMembership, dispatch_uid="tenancy_role_change_resets_grants")
def role_change_resets_grants(sender, instance, raw=False, **kwargs):
    """تغيير صفة العضوية لا يُبقي منحاً قديماً: تُحذف المنح الصريحة (allowed=True) فيبدأ المستخدم بأقل صلاحية.
    (الحذف يُضيّق الصلاحيات فقط؛ المنح الجديدة صريحة من المدير الأساسي)."""
    if raw or not instance.pk:
        return
    old = HospitalMembership.objects.filter(pk=instance.pk).values_list("role", flat=True).first()
    if old is not None and old != instance.role:
        from accounts.models import ManagerAccess
        from core.permissions import clear_manager_cache

        ManagerAccess.objects.filter(user_id=instance.user_id, allowed=True).delete()
        clear_manager_cache(instance.user_id)
