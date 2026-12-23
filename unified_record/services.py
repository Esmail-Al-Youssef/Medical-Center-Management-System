"""منطق السجل الموحّد. كل دالة تتحقق من مستشفى المنفّذ بنفسها (Fail Closed) ولا تثق بمدخلات المتصفح."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    AccessLog, IdentityLinkEvent, BreakGlassEvent, BreakGlassLog, ChangeLog, ClinicalEntry, ConsentLog, EntryKind, EntryStatus,
    MedicalConsent, KIND_SCOPE, Scope,
)

# قيم مقترحة وقابلة للتهيئة (غير معتمدة طبياً بعد). المشاركة بين المستشفيات معطّلة افتراضياً حتى تُعتمد السياسة (M-06/M-07/M-08).
def sharing_enabled():
    from django.conf import settings

    return bool(getattr(settings, "MCMS_UNIFIED_RECORD_SHARING_ENABLED", False))


def _cfg(name, default):
    from django.conf import settings

    return int(getattr(settings, name, default))


def max_consent_days():
    return _cfg("MCMS_CONSENT_MAX_DAYS", 365)


def min_reason():
    return _cfg("MCMS_BREAK_GLASS_MIN_REASON", 15)


def _require_sharing():
    if not sharing_enabled():
        raise ValidationError("مشاركة السجل بين المستشفيات معطّلة حتى اعتماد السياسة الطبية.")


def _same_hospital(user, hospital):
    from core.branches import get_hospital, legacy_compat, user_hospital, user_is_branch_admin

    if hospital is None:
        return False
    if user_is_branch_admin(user):
        # V5: مالك المنصة يعمل داخل المستشفى المختار في جلسته فقط (يحدّده BranchMiddleware ويتحقق من فعاليته).
        return not legacy_compat() and get_hospital() == hospital
    return user_hospital(user) == hospital


def _is_owner(user):
    from core.branches import user_is_branch_admin

    return user_is_branch_admin(user)


VERIFICATION_BASES = ("NATIONAL_ID", "PASSPORT", "FAMILY_BOOK", "OTHER_OFFICIAL")


def _norm(value):
    return " ".join((value or "").split()).casefold()


def link_identity(patient, identity, actor, verified, *, basis="", note=""):
    """ربط ملف مريض بهوية موجودة: فعل صريح، بتحقق مستندي، لا دمج بالتشابه، وملف مستشفى آخر لا يُعدَّل. يُسجَّل في IdentityLinkEvent."""
    if not verified:
        raise ValidationError("الربط يتطلب التحقق من الهوية بمستند رسمي.")
    if not _same_hospital(actor, patient.hospital):
        raise PermissionDenied("لا تملك صلاحية على ملف هذا المريض.")
    if patient.identity_id == identity.pk:
        return patient
    if patient.identity and patient.identity.patient_files.exclude(pk=patient.pk).exists():
        raise ValidationError("ملف المريض مرتبط أصلاً بهوية تضم ملفات أخرى؛ يلزم فكّ الربط أولاً.")
    if identity.patient_files.filter(hospital=patient.hospital).exists():
        raise ValidationError("للهوية ملف في هذا المستشفى أصلاً.")
    with transaction.atomic():
        old = patient.identity
        other = identity.patient_files.exclude(hospital=patient.hospital).select_related("hospital").first()
        patient.identity = identity
        patient.save(update_fields=["identity", "updated_at"])
        IdentityLinkEvent.objects.create(
            hospital=patient.hospital, identity=identity, actor=actor, patient=patient, action="LINK", from_identity=old,
            source_hospital=other.hospital if other else None, verification_basis=basis[:20], consent_basis=note[:255],
            details=f"ملف {patient.medical_number}",
        )
    return patient


CONSENT_METHODS = ("WRITTEN_FORM", "E_SIGNATURE")


def link_by_identity_number(*, patient, identity_number, basis, consent_method, consent_ref, actor_confirmed, actor):
    """ربط بطلب صريح: يقدّم المريض رقم هويته الموحّدة (UID-…)، وتُطابَق بياناته مطابقة تامة (اسم+أم+ميلاد، وكذلك الرقم الوطني
    إن وُجد على الطرفين). لا بحث بالتشابه ولا اقتراحات. رسالة الفشل موحّدة كي لا تكشف وجود هوية."""
    from patients.models import PatientIdentity

    generic = ValidationError("تعذّر التحقق: رقم الهوية الموحّدة أو البيانات غير مطابقة.")
    if basis not in VERIFICATION_BASES:
        raise ValidationError("اختر أساس التحقق من الهوية.")
    if consent_method not in CONSENT_METHODS or not (consent_ref or "").strip() or not actor_confirmed:
        raise ValidationError("وثّق موافقة المريض: الطريقة ومرجع النموذج وتأكيد الموافقة (نص حر وحده لا يكفي).")
    note = f"{consent_method}:{consent_ref.strip()}"
    identity = PatientIdentity.objects.filter(identity_number=(identity_number or "").strip().upper()).first()
    if identity is None:
        raise generic
    same = (
        _norm(identity.full_name) == _norm(patient.full_name)
        and _norm(identity.mother_name) == _norm(patient.mother_name)
        and identity.birth_date == patient.birth_date
        and identity.gender == patient.gender
    )
    if not same:
        raise generic
    if identity.national_id and patient.national_id and identity.national_id != patient.national_id:
        raise generic
    return link_identity(patient, identity, actor, True, basis=basis, note=note.strip())


def unlink_identity(*, patient, actor, reason):
    """فكّ ربط آمن: ينشئ هوية جديدة لملف هذا المستشفى فقط. لا يُحذف أي سجل طبي: مدخلات مستشفى المريض تنتقل مع ملفه،
    ومدخلات المستشفيات الأخرى تبقى مع الهوية القديمة. موافقات المشاركة الصادرة من هذا المستشفى على الهوية القديمة تُسحب وتُسجَّل."""
    from patients.models import PatientIdentity

    if not _same_hospital(actor, patient.hospital):
        raise PermissionDenied("لا تملك صلاحية على ملف هذا المريض.")
    if not (reason or "").strip():
        raise ValidationError("اكتب سبب فكّ الربط.")
    old = patient.identity
    if old is None or not old.patient_files.exclude(pk=patient.pk).exists():
        raise ValidationError("ملف المريض غير مرتبط بملفات في مستشفيات أخرى.")
    with transaction.atomic():
        new = PatientIdentity.objects.create(
            full_name=patient.full_name, mother_name=patient.mother_name, birth_date=patient.birth_date,
            gender=patient.gender, national_id=patient.national_id,
        )
        moved = ClinicalEntry.objects.filter(identity=old, source_hospital=patient.hospital).update(identity=new)
        for consent in MedicalConsent.objects.select_for_update().filter(identity=old, from_hospital=patient.hospital, withdrawn_at__isnull=True):
            consent.withdrawn_at, consent.withdrawn_by = timezone.now(), actor
            consent.save(update_fields=["withdrawn_at", "withdrawn_by", "updated_at"])
            ConsentLog.objects.create(hospital=patient.hospital, identity=old, actor=actor, consent=consent, action="WITHDRAWN",
                                      details="سُحبت تلقائياً عند فكّ الربط")
        patient.identity = new
        patient.save(update_fields=["identity", "updated_at"])
        other = old.patient_files.exclude(hospital=patient.hospital).select_related("hospital").first()
        IdentityLinkEvent.objects.create(
            hospital=patient.hospital, identity=new, actor=actor, patient=patient, action="UNLINK", from_identity=old,
            source_hospital=other.hospital if other else None, consent_basis=reason.strip()[:255],
            details=f"ملف {patient.medical_number}؛ مدخلات منقولة: {moved}",
        )
    return patient


def grant_consent(*, patient, to_hospital, scopes, purpose, method, valid_from, valid_to, actor, guardian_name=""):
    _require_sharing()
    if not _same_hospital(actor, patient.hospital):
        raise PermissionDenied("لا تملك صلاحية على ملف هذا المريض.")
    if to_hospital is None or to_hospital == patient.hospital or not to_hospital.is_active:
        raise ValidationError("مستشفى مستلم غير صالح.")
    scopes = [s for s in scopes if s in Scope.values]
    if not scopes:
        raise ValidationError("اختر نطاق المعلومات المسموح بمشاركتها.")
    if valid_to < valid_from or (valid_to - valid_from).days > max_consent_days():
        raise ValidationError(f"مدة الموافقة غير صالحة (الحد الأقصى {max_consent_days()} يوماً).")
    if method == "GUARDIAN" and not guardian_name.strip():
        raise ValidationError("اكتب اسم ولي الأمر.")
    with transaction.atomic():
        consent = MedicalConsent.objects.create(
            identity=patient.identity, from_hospital=patient.hospital, to_hospital=to_hospital,
            scopes=",".join(scopes), purpose=purpose, method=method, guardian_name=guardian_name.strip(),
            valid_from=valid_from, valid_to=valid_to, captured_by=actor,
        )
        ConsentLog.objects.create(
            hospital=patient.hospital, identity=patient.identity, actor=actor, consent=consent, action="GRANTED",
            details=f"إلى {to_hospital.name}: {consent.scopes}",
        )
    return consent


def withdraw_consent(consent, actor):
    if not _same_hospital(actor, consent.from_hospital):
        raise PermissionDenied("لا تملك صلاحية سحب هذه الموافقة.")
    with transaction.atomic():
        consent = MedicalConsent.objects.select_for_update().get(pk=consent.pk)
        if consent.withdrawn_at is not None:
            return consent
        consent.withdrawn_at, consent.withdrawn_by = timezone.now(), actor
        consent.save(update_fields=["withdrawn_at", "withdrawn_by", "updated_at"])
        ConsentLog.objects.create(hospital=consent.from_hospital, identity=consent.identity, actor=actor, consent=consent, action="WITHDRAWN")
    return consent


def add_entry(*, patient, kind, text, severity, actor):
    """مدخل سريري يكتبه طبيب في ملف مريض مستشفاه فقط."""
    if getattr(actor, "role", None) != "DOCTOR":
        raise PermissionDenied("الإدخال السريري للطبيب فقط.")
    if not _same_hospital(actor, patient.hospital):
        raise PermissionDenied("لا يمكن الكتابة في ملف مستشفى آخر.")
    if kind not in EntryKind.values or not text.strip():
        raise ValidationError("بيانات المدخل غير صالحة.")
    with transaction.atomic():
        entry = ClinicalEntry.objects.create(
            identity=patient.identity, source_hospital=patient.hospital, source_patient=patient,
            kind=kind, text=text.strip(), severity=severity.strip(), entered_by=actor,
        )
        ChangeLog.objects.create(hospital=patient.hospital, identity=patient.identity, actor=actor, entry=entry, action="CREATED")
    return entry


def correct_entry(entry, *, text, severity, reason, actor):
    """التصحيح بمدخل جديد يحلّ محل القديم (القديم يبقى). فقط الطبيب في مستشفى المصدر."""
    if getattr(actor, "role", None) != "DOCTOR" or not _same_hospital(actor, entry.source_hospital):
        raise PermissionDenied("لا يمكن تعديل مدخل مستشفى آخر.")
    if not reason.strip() or not text.strip():
        raise ValidationError("اكتب النص وسبب التصحيح.")
    with transaction.atomic():
        old = ClinicalEntry.objects.select_for_update().get(pk=entry.pk)
        if old.status != EntryStatus.ACTIVE:
            raise ValidationError("المدخل ليس سارياً ولا يُصحَّح.")
        new = ClinicalEntry.objects.create(
            identity=old.identity, source_hospital=old.source_hospital, source_patient=old.source_patient,
            kind=old.kind, text=text.strip(), severity=severity.strip(), entered_by=actor,
            supersedes=old, correction_reason=reason.strip(),
        )
        old.status = EntryStatus.SUPERSEDED
        old.save(update_fields=["status", "updated_at"])
        ChangeLog.objects.create(hospital=old.source_hospital, identity=old.identity, actor=actor, entry=new, action="CORRECTED", details=reason[:255])
    return new


def open_break_glass(*, patient, reason, actor):
    """وصول طارئ: لأي طبيب/ممرض في مستشفاه، بسبب مكتوب، لمدة قصيرة، ويُراجع لاحقاً."""
    _require_sharing()
    if getattr(actor, "role", None) not in ("DOCTOR", "NURSE"):
        raise PermissionDenied("الوصول الطارئ للكادر السريري فقط.")
    if not _same_hospital(actor, patient.hospital):
        raise PermissionDenied("لا تملك صلاحية على ملف هذا المريض.")
    if len((reason or "").strip()) < min_reason():
        raise ValidationError(f"اكتب سبب الطوارئ بوضوح ({min_reason()} حرفاً على الأقل).")
    with transaction.atomic():
        event = BreakGlassEvent.objects.create(
            identity=patient.identity, hospital=patient.hospital, user=actor, reason=reason.strip(),
            expires_at=BreakGlassEvent.default_expiry(),
        )
        BreakGlassLog.objects.create(hospital=patient.hospital, identity=patient.identity, actor=actor, event=event, action="OPENED", details=reason[:255])
    return event


def review_break_glass(event, actor):
    from core.branches import user_is_branch_admin, user_is_branch_manager

    if not ((user_is_branch_manager(actor) or user_is_branch_admin(actor)) and _same_hospital(actor, event.hospital)):
        raise PermissionDenied("مراجعة الوصول الطارئ لمدير المستشفى فقط.")
    if event.reviewed_at is None:
        event.reviewed_by, event.reviewed_at = actor, timezone.now()
        event.save(update_fields=["reviewed_by", "reviewed_at", "updated_at"])
        BreakGlassLog.objects.create(hospital=event.hospital, identity=event.identity, actor=actor, event=event, action="REVIEWED")
    return event


def visible_entries(*, patient, user):
    """مدخلات سجل المريض المسموح للمستخدم رؤيتها: مستشفاه دائماً + مستشفيات أخرى بموافقة سارية أو طوارئ مفتوحة.

    يرجع (queryset، طريقة الوصول للمصادر الخارجية). كل اطلاع يُسجَّل. الملفات الحرة القديمة لا تُشارك."""
    if not _same_hospital(user, patient.hospital):
        raise PermissionDenied("لا تملك صلاحية على ملف هذا المريض.")
    identity = patient.identity
    now = timezone.now()
    today = timezone.localdate()
    base = ClinicalEntry.objects.filter(identity=identity, status=EntryStatus.ACTIVE)
    own = base.filter(source_hospital=patient.hospital)
    via, foreign = "OWN", base.none()
    if not sharing_enabled():
        pass  # السياسة غير معتمدة: لا مشاركة عبر المستشفيات (موافقة أو طوارئ) — بيانات المستشفى نفسه فقط
    elif BreakGlassEvent.objects.filter(identity=identity, hospital=patient.hospital, user=user, expires_at__gte=now).exists():
        via, foreign = "BREAK_GLASS", base.exclude(source_hospital=patient.hospital)
    else:
        from django.db.models import Q

        consents = [
            c for c in MedicalConsent.objects.filter(
                identity=identity, to_hospital=patient.hospital, withdrawn_at__isnull=True, valid_from__lte=today, valid_to__gte=today
            )
        ]
        cond = Q(pk__in=[])
        for consent in consents:
            kinds = [k for k, sc in KIND_SCOPE.items() if sc in consent.scope_list()]
            cond |= Q(source_hospital=consent.from_hospital, kind__in=kinds)
        if consents:
            via, foreign = "CONSENT", base.filter(cond)
    entries = (own | foreign).select_related("source_hospital", "entered_by").distinct().order_by("-created_at")
    AccessLog.objects.create(
        hospital=patient.hospital, identity=identity, actor=user, via=via,
        entries_count=entries.count(), details=f"ملف {patient.medical_number}" + (" — اطلاع إداري (مالك المنصة)" if _is_owner(user) else ""),
    )
    return entries, via
