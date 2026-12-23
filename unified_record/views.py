import datetime

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from accounts.models import UserRole
from core.branches import scope_patients
from core.mixins import RoleRequiredMixin
from patients.models import Patient

from . import services
from .forms import BreakGlassForm, ConsentForm, CorrectionForm, EntryForm, IdentityLinkForm, IdentityUnlinkForm
from .models import BreakGlassEvent, ClinicalEntry, MedicalConsent

CLINICAL = [UserRole.DOCTOR, UserRole.NURSE, UserRole.ADMIN]
CONSENT_STAFF = [UserRole.DOCTOR, UserRole.RECEPTIONIST, UserRole.ADMIN]


def _patient(request, pk):
    """ملف المريض ضمن نطاق مستشفى المستخدم فقط؛ خارجه 404 (لا نكشف وجوده)."""
    qs = scope_patients(Patient.objects.select_related("hospital", "identity"), request)
    if request.hospital is not None:
        qs = qs.filter(hospital=request.hospital)
    else:
        qs = qs.none()
    return get_object_or_404(qs, pk=pk)


class _Base(LoginRequiredMixin, RoleRequiredMixin):
    pass


class RecordView(_Base, TemplateView):
    allowed_roles = CLINICAL + [UserRole.RECEPTIONIST]
    template_name = "unified_record/record.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = _patient(self.request, self.kwargs["pk"])
        user = self.request.user
        context["patient"] = patient
        if user.role in CLINICAL:
            try:
                entries, via = services.visible_entries(patient=patient, user=user)
            except PermissionDenied:
                raise
            context["entries"], context["via"] = entries, via
        consents = MedicalConsent.objects.filter(identity=patient.identity, from_hospital=patient.hospital).select_related("to_hospital")
        context["consents"] = consents
        context["incoming"] = MedicalConsent.objects.filter(identity=patient.identity, to_hospital=patient.hospital).select_related("from_hospital")
        context["consent_form"] = ConsentForm(hospital=patient.hospital)
        context["entry_form"] = EntryForm()
        context["correction_form"] = CorrectionForm()
        context["break_form"] = BreakGlassForm()
        context["is_doctor"] = user.role == UserRole.DOCTOR
        context["can_break_glass"] = user.role in (UserRole.DOCTOR, UserRole.NURSE)
        context["can_consent"] = user.role in CONSENT_STAFF
        context["link_form"] = IdentityLinkForm()
        context["unlink_form"] = IdentityUnlinkForm()
        context["identity_shared"] = bool(patient.identity_id) and patient.identity.patient_files.exclude(pk=patient.pk).exists()
        context["sharing_enabled"] = services.sharing_enabled()
        return context


class _PostBase(_Base, View):
    http_method_names = ["post"]

    def back(self, patient):
        return redirect("unified_record:record", pk=patient.pk)

    def fail(self, request, patient, error):
        messages.error(request, error if isinstance(error, str) else "; ".join(error.messages))
        return self.back(patient)


class ConsentAddView(_PostBase):
    allowed_roles = CONSENT_STAFF

    def post(self, request, pk):
        patient = _patient(request, pk)
        form = ConsentForm(request.POST, hospital=patient.hospital)
        if not form.is_valid():
            return self.fail(request, patient, _("بيانات الموافقة غير صالحة."))
        data = form.cleaned_data
        try:
            services.grant_consent(
                patient=patient, to_hospital=data["to_hospital"], scopes=data["scopes"], purpose=data["purpose"],
                method=data["method"], guardian_name=data["guardian_name"], valid_from=datetime.date.today(),
                valid_to=data["valid_to"], actor=request.user,
            )
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.success(request, _("تم تسجيل موافقة المشاركة."))
        return self.back(patient)


class ConsentWithdrawView(_PostBase):
    allowed_roles = CONSENT_STAFF

    def post(self, request, pk, consent_pk):
        patient = _patient(request, pk)
        consent = get_object_or_404(MedicalConsent, pk=consent_pk, identity=patient.identity, from_hospital=patient.hospital)
        services.withdraw_consent(consent, request.user)
        messages.success(request, _("تم سحب الموافقة."))
        return self.back(patient)


class EntryAddView(_PostBase):
    allowed_roles = [UserRole.DOCTOR]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض

    def post(self, request, pk):
        patient = _patient(request, pk)
        form = EntryForm(request.POST)
        if not form.is_valid():
            return self.fail(request, patient, _("بيانات المدخل غير صالحة."))
        try:
            services.add_entry(patient=patient, actor=request.user, **form.cleaned_data)
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.success(request, _("تمت إضافة المدخل السريري."))
        return self.back(patient)


class EntryCorrectView(_PostBase):
    allowed_roles = [UserRole.DOCTOR]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض

    def post(self, request, pk, entry_pk):
        patient = _patient(request, pk)
        entry = get_object_or_404(ClinicalEntry, pk=entry_pk, identity=patient.identity, source_hospital=patient.hospital)
        form = CorrectionForm(request.POST)
        if not form.is_valid():
            return self.fail(request, patient, _("بيانات التصحيح غير صالحة."))
        try:
            services.correct_entry(entry, actor=request.user, **form.cleaned_data)
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.success(request, _("تم التصحيح مع حفظ النسخة السابقة."))
        return self.back(patient)


class BreakGlassView(_PostBase):
    allowed_roles = [UserRole.DOCTOR, UserRole.NURSE]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض

    def post(self, request, pk):
        patient = _patient(request, pk)
        form = BreakGlassForm(request.POST)
        if not form.is_valid():
            return self.fail(request, patient, _("اكتب سبب الطوارئ بوضوح (15 حرفاً على الأقل)."))
        try:
            services.open_break_glass(patient=patient, reason=form.cleaned_data["reason"], actor=request.user)
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.warning(request, _("فُتح وصول طارئ لمدة ساعتين وسيُراجع من مدير المستشفى."))
        return self.back(patient)


class IdentityLinkView(_PostBase):
    allowed_roles = CONSENT_STAFF

    def post(self, request, pk):
        patient = _patient(request, pk)
        form = IdentityLinkForm(request.POST)
        if not form.is_valid():
            return self.fail(request, patient, _("بيانات الربط غير صالحة."))
        try:
            data = form.cleaned_data
            services.link_by_identity_number(
                patient=patient, actor=request.user, identity_number=data["identity_number"], basis=data["basis"],
                consent_method=data["consent_method"], consent_ref=data["consent_ref"], actor_confirmed=data["patient_present"],
            )
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.success(request, _("تم ربط ملف المريض بهويته الموحّدة وتسجيل العملية."))
        return self.back(patient)


class IdentityUnlinkView(_PostBase):
    allowed_roles = CONSENT_STAFF

    def post(self, request, pk):
        patient = _patient(request, pk)
        form = IdentityUnlinkForm(request.POST)
        if not form.is_valid():
            return self.fail(request, patient, _("اكتب سبب فكّ الربط."))
        try:
            services.unlink_identity(patient=patient, actor=request.user, reason=form.cleaned_data["reason"])
        except ValidationError as error:
            return self.fail(request, patient, error)
        messages.success(request, _("تم فكّ الربط دون حذف أي سجل طبي."))
        return self.back(patient)


class EmergencyReviewListView(_Base, TemplateView):
    """مراجعة الوصول الطارئ: لمدير المستشفى فقط، وضمن مستشفاه فقط."""
    allowed_roles = [UserRole.ADMIN]
    template_name = "unified_record/emergency_reviews.html"

    def get_context_data(self, **kwargs):
        from core.branches import user_is_branch_admin, user_is_branch_manager

        context = super().get_context_data(**kwargs)
        hospital = getattr(self.request, "hospital", None)
        if hospital is None or not (user_is_branch_manager(self.request.user) or user_is_branch_admin(self.request.user)):
            raise PermissionDenied
        context["events"] = BreakGlassEvent.objects.filter(hospital=hospital).select_related("user", "identity", "reviewed_by").order_by("-created_at")[:200]
        return context


class EmergencyReviewView(_Base, View):
    allowed_roles = [UserRole.ADMIN]

    def post(self, request, event_pk):
        hospital = getattr(request, "hospital", None)
        if hospital is None:
            raise PermissionDenied
        event = get_object_or_404(BreakGlassEvent.objects.filter(hospital=hospital), pk=event_pk)
        services.review_break_glass(event, request.user)  # PermissionDenied لغير مدير المستشفى
        messages.success(request, _("سُجّلت مراجعة الوصول الطارئ."))
        return redirect("unified_record:emergency_reviews")
