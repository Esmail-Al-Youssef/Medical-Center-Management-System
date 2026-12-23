"""
تعدد الفروع.

- كل مركز له فرع رئيسي دائماً. وجود فرع نشط واحد فقط = سلوك المركز الأحادي كما كان تماماً (لا عزل ولا مبدّل).
- السجلات التشغيلية (مواعيد، استقبال، فواتير، ورديات صندوق) تُختم تلقائياً بالفرع النشط عند الإنشاء.
- مالك المنصة يختار مستشفى ثم «كل فروعه» أو فرعاً؛ الموظف يرى الفروع المعيّنة له داخل مستشفاه فقط
  (بلا تعيين صريح: الفرع الوحيد إن كان وحيداً وإلا لا شيء)، ويعمل في فرع واحد في كل مرة.
"""
import threading
from contextlib import contextmanager

from django.core.exceptions import PermissionDenied
import logging

SESSION_KEY = "mc_branch"
HOSPITAL_SESSION_KEY = "mc_hospital"
ALL = "all"

_local = threading.local()


class NoHospitalContext(PermissionDenied):
    """لا يمكن تحديد المستشفى لهذه العملية (Fail Closed): نرفض بدل أن نختار مستشفى عشوائياً."""


def set_stamp_branch(branch):
    _local.branch = branch


def set_scope_ids(ids):
    _local.scope_ids = ids


def set_hospital(hospital):
    _local.hospital = hospital


def get_hospital():
    return getattr(_local, "hospital", None)


def set_multi_hospital(value):
    """تخزين مؤقت لطلب واحد (يضبطه BranchMiddleware ويمسحه عند نهاية الطلب)."""
    _local.multi = value


def legacy_compat():
    """وضع التوافق مع النشر القديم أحادي المستشفى (تخمينات قديمة: المستشفى الوحيد/الفرع الوحيد/مالك بوصول سريري).
    افتراضياً مُعطَّل (Fail Closed). يُفعَّل فقط عبر MCMS_LEGACY_COMPAT=1 أو في مشغّل الاختبارات القديمة، ويُمنع في الإنتاج."""
    from django.conf import settings

    return bool(getattr(settings, "MCMS_LEGACY_COMPAT", False))


def multi_hospital():
    """هل يوجد أكثر من مستشفى؟ (عندها يصبح غياب السياق = رفض لا «اعرض كل شيء»)."""
    cached = getattr(_local, "multi", None)
    if cached is not None:
        return cached
    from django.db.utils import DatabaseError

    from .models import Hospital

    try:
        return Hospital.objects.count() > 1
    except DatabaseError:
        # الجداول غير موجودة بعد (قاعدة فارغة قبل migrate): لا نفشل عند استيراد النماذج/النماذج النموذجية.
        # لا يُخزَّن شيء؛ وغياب السياق يبقى مرفوضاً (Fail Closed) لأن _no_context_blocks يفحص legacy_compat أولاً.
        from django.db import connection

        if connection.in_atomic_block:
            raise
        return False


def sole_hospital():
    from .models import Hospital

    items = list(Hospital.objects.all()[:2])
    return items[0] if len(items) == 1 else None


@contextmanager
def unscoped():
    """سياق صريح للصيانة/الأوامر/المالك: يعطّل الرفض عند غياب السياق. لا يُستعمل في مسار طلب عادي."""
    previous = getattr(_local, "unscoped", False)
    _local.unscoped = True
    try:
        yield
    finally:
        _local.unscoped = previous


def is_unscoped():
    return getattr(_local, "unscoped", False)


def current_scope_ids():
    """معرّفات الفروع المسموحة للطلب الحالي (None = بلا سياق)."""
    return getattr(_local, "scope_ids", None)


def _no_context_blocks():
    """بلا سياق فروع: مسموح فقط في نشر مستشفى واحد أو داخل unscoped()."""
    return (not legacy_compat() or multi_hospital()) and not is_unscoped()


def scope_current(queryset, field="branch"):
    """نفس scope() لكن للدوال التي لا تستلم request (تقرأ فرع الطلب الحالي)."""
    ids = current_scope_ids()
    if ids is None:
        return queryset.none() if _no_context_blocks() else queryset
    return queryset.filter(**{f"{field}_id__in": ids})


class NoMainBranch(NoHospitalContext):
    """مستشفى بلا فرع رئيسي: لا يُخمَّن ولا يُنشأ تلقائياً."""


def get_stamp_branch():
    return getattr(_local, "branch", None)


def main_branch(hospital=None):
    """الفرع الرئيسي لمستشفى. بلا مستشفى معروف ومع تعدد المستشفيات: رفض (لا تخمين)."""
    from .models import Branch

    hospital = hospital or get_hospital()
    if hospital is None and legacy_compat():
        hospital = sole_hospital()  # وضع التوافق القديم فقط
    if hospital is None:
        raise NoHospitalContext("لا يمكن تحديد المستشفى لهذه العملية.")
    branch = Branch.objects.filter(hospital=hospital, is_main=True).first()
    if branch:
        return branch
    # لا إنشاء ولا ترقية تلقائية: الفرع الرئيسي يُنشأ فقط في معالج المستشفى أو بعملية إدارية صريحة.
    logging.getLogger("mcms.security").error("no_main_branch hospital=%s", getattr(hospital, "pk", None))
    raise NoMainBranch("لا يوجد فرع رئيسي لهذا المستشفى. أنشئه من معالج المستشفى أو بعملية إدارية صريحة.")


def stamp_branch(sender, instance, **kwargs):
    """pre_save: يضع الفرع إن لم يُحدَّد: من الموعد المرتبط (الاستقبال) أو الفرع النشط أو الرئيسي."""
    if getattr(instance, "branch_id", None) is not None:
        return
    branch_id = None
    appointment_id = getattr(instance, "appointment_id", None)
    if appointment_id:
        from appointments.models import Appointment

        branch_id = Appointment.objects.filter(pk=appointment_id).values_list("branch_id", flat=True).first()
    if branch_id is None:
        # الطلبات والوصفات والمتابعات... تتبع فرع زيارتها
        for attr in ("visit", "source_visit"):
            related = getattr(instance, attr, None) if getattr(instance, attr + "_id", None) else None
            if related is not None and getattr(related, "branch_id", None) is not None:
                branch_id = related.branch_id
                break
    if branch_id is not None:
        instance.branch_id = branch_id
        return
    instance.branch = get_stamp_branch() or main_branch()


def user_is_branch_manager(user):
    """مدير فرع: يحمل دور ADMIN تقنياً لكنه مقيّد بفرعه ولا يصل لإعدادات المركز العامة."""
    return bool(
        getattr(user, "role", None) == "ADMIN"
        and getattr(user, "is_branch_manager", False)
        and not getattr(user, "is_superuser", False)
    )


def user_is_branch_admin(user):
    """مدير النظام الأساسي: يصل لكل الفروع."""
    if getattr(user, "is_superuser", False):
        return True
    return getattr(user, "role", None) == "ADMIN" and not getattr(user, "is_branch_manager", False)


user_is_platform_owner = user_is_branch_admin  # اسم أوضح لنفس الفحص (V5): مالك المنصة = superuser أو ADMIN غير مدير مستشفى


def owner_has_hospital_context(request):
    """مالك منصة اختار مستشفى فعّالاً في جلسته (request.hospital يُضبط من BranchMiddleware)."""
    user = getattr(request, "user", None)
    return bool(
        user is not None and getattr(user, "is_authenticated", False)
        and user_is_branch_admin(user) and getattr(request, "hospital", None) is not None
    )


def set_owner_context(request, hospital):
    """يثبّت مستشفى المالك في الجلسة ويمسح سياق الفرع السابق (لا خلط بين مستشفيين)."""
    request.session[HOSPITAL_SESSION_KEY] = hospital.pk
    request.session.pop(SESSION_KEY, None)
    request.session.modified = True


def clear_owner_context(request):
    """العودة إلى لوحة المنصة: يمسح المستشفى والفرع من الجلسة."""
    request.session.pop(HOSPITAL_SESSION_KEY, None)
    request.session.pop(SESSION_KEY, None)
    request.session.modified = True


def user_hospital(user):
    """مستشفى المستخدم من عضويته (لا من مدخلات المتصفح). المالك بلا مستشفى ثابت. يُخزَّن على الكائن."""
    if not getattr(user, "is_authenticated", False) or user_is_branch_admin(user):
        return None
    if hasattr(user, "_mc_hospital"):
        return user._mc_hospital
    hospital = None
    if getattr(user, "role", None) == "PATIENT":
        patient = getattr(user, "patient_profile", None)
        branch = getattr(patient, "branch", None)
        hospital = getattr(branch, "hospital", None)
    else:
        membership = getattr(user, "hospital_membership", None) if user.pk else None
        hospital = membership.hospital if membership is not None else None
    if hospital is None and legacy_compat() and not multi_hospital():
        hospital = sole_hospital()  # وضع التوافق القديم فقط: لا تخمين في الوضع الآمن
    user._mc_hospital = hospital
    return hospital


def _hospital_branches(hospital):
    from .models import Branch

    return Branch.objects.filter(is_active=True, hospital=hospital)


def allowed_branches(user, hospital=None):
    """الفروع النشطة المتاحة للمستخدم داخل مستشفاه فقط (قائمة). Fail Closed عند غياب المستشفى."""
    from .models import Branch

    if not getattr(user, "is_authenticated", False):
        return []
    if user_is_branch_admin(user):
        if hospital is not None:
            return list(_hospital_branches(hospital))
        return [] if (multi_hospital() or not legacy_compat()) else list(Branch.objects.filter(is_active=True))
    own = user_hospital(user)
    if own is None:
        return []
    active = _hospital_branches(own)
    assigned = list(active.filter(staff=user))
    if user_is_branch_manager(user):
        return assigned  # مدير الفرع: ما عُيّن له فقط
    if assigned:
        return assigned
    if not legacy_compat():
        return []  # بلا تعيين صريح = لا فروع (لا منح تلقائي، يذهب لقائمة المراجعة)
    everything = list(active)
    return everything if len(everything) == 1 else []  # وضع التوافق القديم: الفرع الوحيد فقط


def owner_hospital(request):
    """مستشفى المالك الحالي: من الجلسة، وإلا المستشفى الوحيد، وإلا لا شيء."""
    from .models import Hospital

    chosen = request.session.get(HOSPITAL_SESSION_KEY) if hasattr(request, "session") else None
    if chosen:
        hospital = Hospital.objects.filter(pk=chosen, is_active=True).first()
        if hospital:
            return hospital
    return sole_hospital() if legacy_compat() else None


def resolve_context(request):
    """يحدّد المستشفى والفرع النشط ويضبط request.hospital / branch / branch_ids / allowed_branches."""
    request.hospital = None
    request.branch = None
    request.branch_ids = None
    request.allowed_branches = []
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    is_admin = user_is_branch_admin(user)
    hospital = owner_hospital(request) if is_admin else user_hospital(user)
    request.hospital = hospital
    set_hospital(hospital)
    if hospital is None and not is_admin:
        request.branch_ids = []  # لا مستشفى = لا بيانات (Fail Closed)
        return None
    if getattr(user, "role", None) == "PATIENT":
        request.branch_ids = list(_hospital_branches(hospital).values_list("pk", flat=True))
        return None
    allowed = allowed_branches(user, hospital)
    request.allowed_branches = allowed
    if is_admin and hospital is None:
        request.branch_ids = []  # تعدد مستشفيات ولم يُختر واحد
        return None
    if len(allowed) <= 1:
        only = allowed[0] if allowed else None
        if only is None:
            request.branch_ids = []
            return None
        from .models import Branch

        # الوضع الصارم: يُحدَّد الفرع دائماً (وإلا بقي branch_ids=None فتُرجع كل دوال العزل .none() وتختفي السجلات المنشأة).
        if multi_hospital() or not legacy_compat() or Branch.objects.filter(is_active=True).count() > 1:
            request.branch, request.branch_ids = only, [only.pk]
        return only
    chosen = request.session.get(SESSION_KEY)
    if is_admin and chosen in (None, ALL):
        if multi_hospital():
            request.branch_ids = [b.pk for b in allowed]
        return main_branch(hospital)
    by_pk = {str(b.pk): b for b in allowed}
    branch = by_pk.get(str(chosen)) or allowed[0]
    request.branch, request.branch_ids = branch, [branch.pk]
    return branch


def write_branch(request):
    """فرع الكتابة الحالي: الفرع النشط، وإلا الرئيسي (وضع «كل الفروع» للمدير)."""
    return getattr(request, "branch", None) or main_branch(getattr(request, "hospital", None))


def scope(queryset, request, field="branch"):
    """يحصر الاستعلام بفرع المستخدم النشط عند تعدد الفروع، وإلا يُرجعه كما هو."""
    ids = getattr(request, "branch_ids", None)
    if ids is None:
        return queryset.none() if _no_context_blocks() else queryset
    return queryset.filter(**{f"{field}_id__in": ids})


def scope_patients(queryset, request):
    """مرضى الفرع: من سُجّل فيه أو له موعد فيه. بفرع واحد لا تقييد."""
    ids = getattr(request, "branch_ids", None)
    if ids is None:
        return queryset.none() if _no_context_blocks() else queryset
    from django.db.models import Q

    return queryset.filter(
        Q(branch_id__in=ids) | Q(appointments__branch_id__in=ids) | Q(known_branches__in=ids)
    ).distinct()


def scope_by(queryset, lookup):
    """تقييد بمسار علاقة عام (مثل user__branches أو branch) بفروع الطلب الحالي."""
    ids = current_scope_ids()
    if ids is None:
        return queryset.none() if _no_context_blocks() else queryset
    return queryset.filter(**{f"{lookup}__in": ids}).distinct()


def scope_patients_current(queryset):
    """مثل scope_patients لكن بفروع الطلب الحالي (للدوال بلا request)."""
    ids = current_scope_ids()
    if ids is None:
        return queryset.none() if _no_context_blocks() else queryset
    from django.db.models import Q

    return queryset.filter(
        Q(branch_id__in=ids) | Q(appointments__branch_id__in=ids) | Q(known_branches__in=ids)
    ).distinct()


def scope_choice_fields(form):
    """يقيّد قوائم المريض/الزيارة/الطبيب في نماذج الإدارة بفرع الطلب."""
    fields = form.fields
    if "patient" in fields:
        fields["patient"].queryset = scope_patients_current(fields["patient"].queryset)
    if "visit" in fields:
        fields["visit"].queryset = scope_current(fields["visit"].queryset)
    if "ordered_by" in fields:
        fields["ordered_by"].queryset = scope_by(fields["ordered_by"].queryset, "user__branches")


CATALOG_LABELS = {"departments.specialty", "departments.clinic", "laboratory.labtest", "pharmacy.medication", "pharmacy.supplier"}


class CatalogScopeMixin:
    """يقيّد قوائم الاختيار (تخصص، عيادة، تحليل، دواء، مورد) بكتالوج فرع الطلب.
    ضروري لأن querysets المعرّفة على مستوى الصنف تُحسب قبل معرفة الفرع."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django import forms

        is_model_form = isinstance(self, forms.ModelForm)
        for field in self.fields.values():
            queryset = getattr(field, "queryset", None)
            if queryset is not None and queryset.model._meta.label_lower in CATALOG_LABELS:
                model = queryset.model
                if getattr(model._default_manager, "mc_catalog_manager", False):
                    # queryset الصنف مُجمَّد وقت الاستيراد (فارغ في الوضع الصارم، أو مقيّد بفرع أول طلب استورد الملف):
                    # نعيد بناءه من المدير الآن ليُقيَّد بفروع هذا الطلب.
                    fresh = model._default_manager.all()
                    if not is_model_form and any(f.name == "is_active" for f in model._meta.fields):
                        fresh = fresh.filter(is_active=True)
                    queryset = fresh
                field.queryset = scope_current(queryset)


def _manager_base():
    from django.db import models

    class BranchCatalogManager(models.Manager):
        """يقيّد كتالوجات الفرع (تخصصات، أدوية، تحاليل) بفروع الطلب الحالي تلقائياً.
        خارج الطلبات (أوامر الإدارة، الأدمن، الاختبارات بفرع واحد) لا يوجد تقييد."""

        mc_catalog_manager = True

        def get_queryset(self):
            queryset = super().get_queryset()
            ids = current_scope_ids()
            if ids is None:
                return queryset.none() if _no_context_blocks() else queryset
            return queryset.filter(branch_id__in=ids)

    return BranchCatalogManager


def catalog_manager():
    return _manager_base()()


class BranchUniqueFormMixin:
    """بديل unique=True بعد جعل الأسماء/الرموز فريدة لكل فرع (ModelForm لا يتحقق منها لأن الفرع ليس حقلاً)."""

    branch_unique = ()  # ((اسم الحقل، رسالة الخطأ), ...)

    def clean(self):
        cleaned = super().clean()
        branch_id = self.instance.branch_id or (get_stamp_branch() or main_branch()).pk
        model = self._meta.model
        for field, message in self.branch_unique:
            value = cleaned.get(field)
            if not value:
                continue
            qs = model._base_manager.filter(branch_id=branch_id, **{field: value})
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error(field, message)
        return cleaned


def clone_catalogs(source, target):
    """ينسخ كتالوجات فرع إلى فرع جديد (تخصصات، تحاليل، أدوية بلا مخزون) ليبدأ مدير الفرع من قاعدة جاهزة ثم يعدّل ما يشاء."""
    from departments.models import Specialty
    from laboratory.models import LabTest
    from pharmacy.models import Medication

    for model, key in ((Specialty, "name"), (LabTest, "code"), (Medication, "code")):
        have = set(model._base_manager.filter(branch=target).values_list(key, flat=True))
        for obj in list(model._base_manager.filter(branch=source)):
            if getattr(obj, key) in have:
                continue
            obj.pk = None
            obj.id = None
            obj._state.adding = True
            obj.branch = target
            obj.save()
