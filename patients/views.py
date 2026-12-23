"""
عروض تطبيق patients.

وفق مصفوفة الصلاحيات في docs/ARCHITECTURE.md: تسجيل/تعديل
بيانات التواصل متاح لـADMIN وRECEPTIONIST، بينما عرض ملف مريض
محدَّد متاح لأدوار أوسع (الطبيب يرى مرضاه — سيُقيَّد نطاقه فعلياً
لاحقاً في medical_records وappointments عبر OwnedRecordMixin من
core؛ patients نفسه في هذه المرحلة يوفّر فقط CRUD الإداري الأساسي
لموظف الاستقبال والمدير).
"""
from django.utils.translation import gettext_lazy as _, gettext
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView, View

import secrets

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect

from accounts.models import User, UserRole
from core.branches import scope_patients
from core.mixins import RoleRequiredMixin

from core.exports import CsvExportMixin

from .forms import PatientForm, normalize_national_id
from .models import Patient
from medical_records.models import AuditLog


def _valid_iso_date(value):
    import datetime

    try:
        datetime.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def exact_registry_matches(request):
    """مطابقة دقيقة في السجل المشترك لكل الفروع: رقم وطني أو رقم طبي، أو اسم + اسم الأم + تاريخ الميلاد. لا بحث جزئي."""
    from django.db.models import Q

    q = request.GET.get("q", "").strip()
    mother = request.GET.get("mother", "").strip()
    birth = request.GET.get("birth", "").strip()
    cond = Q(pk__in=[])
    if q:
        nid = normalize_national_id(q)
        if nid:
            cond |= Q(national_id=nid)
        cond |= Q(medical_number__iexact=q)
        if mother and birth and _valid_iso_date(birth):
            cond |= Q(full_name__iexact=q, mother_name__iexact=mother, birth_date=birth)
    qs = Patient.objects.filter(cond)
    # العزل بين المستشفيات: لا مطابقة خارج مستشفى المستخدم (الاطلاع عبر الموافقة يأتي بنموذج السجل الموحّد)
    hospital = getattr(request, "hospital", None)
    if hospital is not None:
        return qs.filter(branch__hospital=hospital)
    from core.branches import multi_hospital

    return qs.none() if multi_hospital() else qs


def other_branch_matches(request):
    """مرضى مطابقون تماماً لكن خارج نطاق فرع المستخدم (لعرض «إضافة لفرعي» بدل تكرار التسجيل)."""
    if getattr(request, "branch_ids", None) is None or not request.GET.get("q"):
        return []
    visible = scope_patients(Patient.objects.all(), request).values("pk")
    return list(exact_registry_matches(request).exclude(pk__in=visible)[:5])


GRANT_SESSION_KEY = "mc_patient_grants"
GRANT_SECONDS = 4 * 3600
LOOKUP_LIMIT = 30  # عمليات بحث دقيق لكل طبيب كل 10 دقائق
LOOKUP_WINDOW = 600


def granted_patient_ids(request):
    """مرضى وصل إليهم الطبيب ببحث دقيق ولم تنتهِ مدة المنحة."""
    import time

    now = time.time()
    grants = request.session.get(GRANT_SESSION_KEY) or {}
    return [int(pk) for pk, ts in grants.items() if now - ts < GRANT_SECONDS]


def _grant_patient(request, patient):
    import time

    now = time.time()
    grants = {pk: ts for pk, ts in (request.session.get(GRANT_SESSION_KEY) or {}).items() if now - ts < GRANT_SECONDS}
    grants[str(patient.pk)] = now
    request.session[GRANT_SESSION_KEY] = grants


def _lookup_rate_exceeded(user):
    from django.core.cache import cache

    key = f"mcms-lookup-{user.pk}"
    cache.add(key, 0, LOOKUP_WINDOW)
    try:
        return cache.incr(key) > LOOKUP_LIMIT
    except ValueError:
        cache.set(key, 1, LOOKUP_WINDOW)
        return False


class PatientStaffMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.RECEPTIONIST]


class PatientListView(CsvExportMixin, PatientStaffMixin, ListView):
    export_filename = "patients"
    export_model_name = "Patient"
    export_columns = (
        (_("الرقم الطبي"), lambda p: p.medical_number),
        (_("الاسم الكامل"), lambda p: p.full_name),
        (_("تاريخ الميلاد"), lambda p: p.birth_date),
        (_("الجنس"), lambda p: p.get_gender_display()),
        (_("الهاتف"), lambda p: p.phone),
    )
    model = Patient
    template_name = "patients/patient_list.html"
    context_object_name = "patients"
    paginate_by = 25

    def get_queryset(self):
        """
        بحث وتصفية بسيطان عبر معامل الاستعلام ?q=، يطابقان الرقم
        الطبي أو الاسم أو الهاتف — تطبيق مباشر لمتطلب "البحث والتصفية"
        (docs/ARCHITECTURE.md). يستفيد من
        الفهارس (Index) المعرَّفة فعلياً في patients/models.py (الدورة 29)
        على full_name وphone لتسريع هذا البحث تحديداً.
        """
        queryset = scope_patients(super().get_queryset(), self.request)
        query = self.request.GET.get("q", "").strip()
        if query:
            from django.db.models import Q

            cond = (
                Q(medical_number__icontains=query)
                | Q(full_name__icontains=query)
                | Q(phone__icontains=query)
                | Q(mother_name__icontains=query)
            )
            nid = normalize_national_id(query)
            if nid:
                cond |= Q(national_id__icontains=nid)
            queryset = queryset.filter(cond)
        mother = self.request.GET.get("mother", "").strip()
        if mother:
            queryset = queryset.filter(mother_name__icontains=mother)
        birth = self.request.GET.get("birth", "").strip()
        if birth:
            queryset = queryset.filter(birth_date=birth) if _valid_iso_date(birth) else queryset.none()
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["other_branch_matches"] = other_branch_matches(self.request)
        return context


class PatientDetailView(LoginRequiredMixin, DetailView):
    """
    عرض الملف الطبي الأساسي للمريض. محمي فقط بـLoginRequiredMixin
    هنا (وليس RoleRequiredMixin محصور) لأن أدواراً متعددة تحتاج رؤية
    ملف مريض (موظف استقبال، ممرض، طبيب، محاسب لبيانات محدودة). تقييد
    "ماذا يرى كل دور تحديداً داخل هذه الصفحة" (وليس "هل يدخلها أصلاً")
    يُطبَّق داخل القالب نفسه حسب request.user.role — توضيح هذا القرار
    هنا مهم لأنه استثناء من نمط AdminOnlyMixin/PatientStaffMixin
    المستخدم في بقية Views هذا التطبيق.
    """

    model = Patient
    template_name = "patients/patient_detail.html"
    context_object_name = "patient"

    def get_queryset(self):
        queryset = super().get_queryset()
        role = getattr(self.request.user, "role", None)
        if role not in [UserRole.ADMIN, UserRole.RECEPTIONIST, UserRole.DOCTOR]:
            raise PermissionDenied(gettext("لا تملك صلاحية عرض ملفات المرضى."))
        if role == UserRole.DOCTOR:
            doctor = getattr(self.request.user, "doctor_profile", None)
            if doctor is None:
                return queryset.none()
            # الطبيب يفتح ملف مريضه، أو أي مريض وصل إليه ببحث دقيق (رقم وطني/طبي أو اسم+أم+ميلاد) خلال مدة المنحة.
            from django.db.models import Q
            return queryset.filter(
                Q(appointments__doctor=doctor) | Q(visits__doctor=doctor) | Q(pk__in=granted_patient_ids(self.request))
            ).distinct()
        return scope_patients(queryset, self.request)

    def get(self, request, *args, **kwargs):
        """يسجل الوصول إلى الملف الديموغرافي دون نسخ أي بيانات طبية إلى السجل."""
        response = super().get(request, *args, **kwargs)
        AuditLog.objects.create(
            model_name="Patient",
            object_id=str(self.object.pk),
            action=AuditLog.Action.VIEW,
            performed_by=request.user,
            details=gettext("عرض الملف الأساسي للمريض"),
        )
        return response


class PatientCreateView(PatientStaffMixin, SuccessMessageMixin, CreateView):
    model = Patient
    form_class = PatientForm
    template_name = "patients/patient_form.html"
    success_message = _("تم تسجيل المريض بنجاح برقم طبي %(medical_number)s.")

    def get_success_message(self, cleaned_data):
        return self.success_message % {"medical_number": self.object.medical_number}

    def get_success_url(self):
        return reverse_lazy("patients:patient_detail", kwargs={"pk": self.object.pk})

    def form_valid(self, form):
        """
        يُعيِّن created_by من request.user فعلياً (لا من الفورم، وفق
        القرار الأمني الموثَّق في patients/forms.py الدورة 30)، ويمرر
        تحذير التكرار المحتمل (إن وُجد) إلى السياق قبل الحفظ النهائي،
        بدل تجاهل get_possible_duplicates() التي وُفِّرت لهذا الغرض
        تحديداً في الدورة السابقة.
        """
        possible_duplicates = form.get_possible_duplicates()
        confirmed = self.request.POST.get("confirm_despite_duplicates") == "1"
        if possible_duplicates.exists() and not confirmed:
            # لا نحفظ؛ نعيد عرض الفورم مع قائمة المرضى المشابهين
            # ليقرر المستخدم (موظف الاستقبال) المتابعة أم لا، وفق
            # القرار الموثَّق في forms.py: تحذير وليس رفضاً آلياً.
            return self.render_to_response(
                self.get_context_data(form=form, possible_duplicates=possible_duplicates)
            )
        form.instance.created_by = self.request.user
        return super().form_valid(form)


class PatientUpdateView(PatientStaffMixin, SuccessMessageMixin, UpdateView):
    model = Patient
    form_class = PatientForm
    template_name = "patients/patient_form.html"
    success_message = _("تم تحديث بيانات المريض بنجاح.")

    def get_queryset(self):
        return scope_patients(super().get_queryset(), self.request)

    def get_success_url(self):
        return reverse_lazy("patients:patient_detail", kwargs={"pk": self.object.pk})


class PatientPortalAccountView(PatientStaffMixin, TemplateView):
    """إنشاء/إلغاء حساب بوابة المريض وربطه بملفه. كلمة المرور المؤقتة تُعرض مرة واحدة ولا تُخزَّن في أي سجل."""

    template_name = "patients/portal_account.html"

    def _patient(self):
        return get_object_or_404(scope_patients(Patient.objects.all(), self.request), pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["patient"] = self._patient()
        context.update(kwargs)
        return context

    def post(self, request, *args, **kwargs):
        patient = self._patient()
        action = request.POST.get("action")
        if action == "unlink" and patient.user_id:
            account = patient.user
            account.is_active = False
            account.save(update_fields=["is_active"])
            patient.user = None
            patient.save(update_fields=["user"])
            AuditLog.objects.create(model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
                                    performed_by=request.user, details=gettext("إلغاء حساب بوابة المريض"))
            messages.success(request, gettext("تم إلغاء حساب البوابة."))
            return redirect("patients:portal_account", pk=patient.pk)
        if action == "create" and not patient.user_id:
            username = (request.POST.get("username") or "").strip()
            if not username or len(username) > 150 or User.objects.filter(username__iexact=username).exists():
                messages.error(request, gettext("اسم المستخدم فارغ أو مستخدم مسبقاً."))
                return redirect("patients:portal_account", pk=patient.pk)
            temp_password = secrets.token_urlsafe(9)
            account = User.objects.create_user(username, password=temp_password, role=UserRole.PATIENT,
                                               first_name=patient.full_name[:150], must_change_password=True)
            patient.user = account
            patient.save(update_fields=["user"])
            AuditLog.objects.create(model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
                                    performed_by=request.user, details=gettext("إنشاء حساب بوابة المريض"))
            response = self.render_to_response(self.get_context_data(temp_password=temp_password, new_username=username))
            response["Cache-Control"] = "no-store"
            return response
        if action == "code" and not patient.user_id:
            from portal.activation import issue_code

            code = issue_code(patient, request.user)
            response = self.render_to_response(self.get_context_data(activation_code=code))
            response["Cache-Control"] = "no-store"
            return response
        return redirect("patients:portal_account", pk=patient.pk)



class PatientTimelineView(PatientDetailView):
    """خط زمني موحد لكل ما جرى للمريض. ما يظهر يتبع دور المستخدم: السريري للطبيب/المدير، المواعيد للاستقبال، الفواتير للمدير/الاستقبال."""

    template_name = "patients/patient_timeline.html"
    LIMIT = 300

    def get_context_data(self, **kwargs):
        from appointments.models import Appointment
        from billing.models import Invoice, InvoiceStatus
        from laboratory.models import LabOrder
        from medical_records.models import Visit
        from pharmacy.models import Prescription
        from radiology.models import RadiologyOrder

        context = super().get_context_data(**kwargs)
        patient, role = self.object, self.request.user.role
        clinical = role in (UserRole.ADMIN, UserRole.DOCTOR)
        events = []

        for a in Appointment.objects.filter(patient=patient).select_related("doctor__user", "clinic")[: self.LIMIT]:
            events.append({"when": a.created_at, "kind": "appointment", "label": gettext("موعد"),
                           "title": f"{a.date} {a.start_time:%H:%M} — {a.doctor}", "detail": a.get_status_display()})
        if clinical:
            for v in Visit.objects.filter(patient=patient).select_related("doctor__user")[: self.LIMIT]:
                events.append({"when": v.created_at, "kind": "visit", "label": gettext("زيارة"),
                               "title": str(v.doctor), "detail": v.chief_complaint[:160]})
            for o in LabOrder.objects.filter(patient=patient).prefetch_related("items__test")[: self.LIMIT]:
                events.append({"when": o.created_at, "kind": "lab", "label": gettext("تحليل"),
                               "title": "، ".join(i.test.name for i in o.items.all())[:160], "detail": o.get_status_display()})
            for r in RadiologyOrder.objects.filter(patient=patient)[: self.LIMIT]:
                events.append({"when": r.created_at, "kind": "radiology", "label": gettext("أشعة"),
                               "title": f"{r.get_modality_display()} — {r.body_site}", "detail": r.get_status_display()})
            for p in Prescription.objects.filter(patient=patient).prefetch_related("items__medication")[: self.LIMIT]:
                events.append({"when": p.created_at, "kind": "prescription", "label": gettext("وصفة"),
                               "title": "، ".join(i.medication.name for i in p.items.all())[:160], "detail": p.get_status_display()})
        if role in (UserRole.ADMIN, UserRole.RECEPTIONIST):
            for inv in Invoice.objects.filter(patient=patient).exclude(status=InvoiceStatus.CANCELLED)[: self.LIMIT]:
                events.append({"when": inv.created_at, "kind": "invoice", "label": gettext("فاتورة"),
                               "title": f"#{inv.pk} — {inv.total_amount}", "detail": inv.get_status_display()})
        events.sort(key=lambda e: e["when"], reverse=True)
        context["events"] = events[: self.LIMIT]
        return context


class PatientShareView(PatientStaffMixin, View):
    """ضمّ مريض مسجَّل في فرع آخر إلى فرع المستخدم بعد مطابقة دقيقة (رقم وطني/طبي أو اسم+أم+ميلاد)."""

    http_method_names = ["post"]

    def post(self, request, pk):
        from core.branches import write_branch

        patient = get_object_or_404(exact_registry_matches(_FakeGet(request.POST, getattr(request, "hospital", None))), pk=pk)
        branch = write_branch(request)
        patient.known_branches.add(branch)
        AuditLog.objects.create(
            model_name="Patient", object_id=str(patient.pk), action=AuditLog.Action.UPDATE,
            performed_by=request.user, details=gettext("ضمّ المريض إلى فرع: %(name)s") % {"name": branch.name},
        )
        messages.success(request, gettext("تمت إضافة المريض إلى فرعك."))
        return redirect("patients:patient_detail", pk=patient.pk)


class _FakeGet:
    """يُمرّر حقول POST بنفس شكل request.GET لإعادة استخدام exact_registry_matches."""

    def __init__(self, data, hospital=None):
        self.GET = data
        self.hospital = hospital  # يحمل مستشفى الطلب الحقيقي ليبقى العزل بين المستشفيات


class PatientLookupView(RoleRequiredMixin, LoginRequiredMixin, TemplateView):
    """بحث دقيق عن مريض في السجل المشترك لكل الفروع (للطبيب): لا قائمة ولا بحث جزئي، وكل عملية تُدقَّق وتخضع لحد معدّل."""

    allowed_roles = [UserRole.DOCTOR, UserRole.ADMIN, UserRole.RECEPTIONIST]
    template_name = "patients/lookup.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        data = self.request.GET
        context["searched"] = bool(data.get("q", "").strip())
        context["result"] = None
        context["throttled"] = False
        if context["searched"]:
            if _lookup_rate_exceeded(self.request.user):
                context["throttled"] = True
            else:
                match = exact_registry_matches(self.request).first()
                context["result"] = match
                AuditLog.objects.create(
                    model_name="Patient", object_id=str(match.pk) if match else "0", action=AuditLog.Action.VIEW,
                    performed_by=self.request.user,
                    details=gettext("بحث دقيق في سجل المرضى") + (" ✓" if match else " ✗"),
                )
                context["can_open"] = bool(match)
                if match and self.request.user.role == UserRole.DOCTOR:
                    _grant_patient(self.request, match)
                elif match:
                    context["can_open"] = scope_patients(Patient.objects.filter(pk=match.pk), self.request).exists()
        return context
