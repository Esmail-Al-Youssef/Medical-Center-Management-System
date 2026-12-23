"""
عروض تطبيق departments: إدارة التخصصات والعيادات والأطباء وجداول العمل.

وفق مصفوفة الصلاحيات في docs/ARCHITECTURE.md، إدارة هذه
الكيانات (إنشاء/تعديل تخصص، عيادة، طبيب) محصورة بدور ADMIN فقط.
العرض (القراءة) متاح لأدوار أوسع لاحقاً عبر views منفصلة للعرض
العام إن احتاج النظام ذلك؛ هذه الدورة تغطي عمليات الإدارة (CRUD)
الأساسية المحصورة بـADMIN كخطوة أولى.
"""
from django.utils.translation import gettext_lazy as _
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.models import UserRole
from core.mixins import RoleRequiredMixin

from .forms import ClinicForm, DoctorForm, NurseForm, SpecialtyForm, WorkScheduleForm
from .models import Clinic, Doctor, Nurse, Specialty, WorkSchedule


class BranchScopedMixin:
    """يقيّد القوائم والتعديل وحقول النماذج بفرع الطلب (مدير الفرع/الموظف متعدد الفروع)."""

    queryset_lookup = None  # مسار علاقة الفرع في النموذج
    form_scopes = {}  # اسم حقل النموذج -> مسار علاقة الفرع في كائناته

    def get_queryset(self):
        from core.branches import scope_by

        queryset = super().get_queryset()
        return scope_by(queryset, self.queryset_lookup) if self.queryset_lookup else queryset

    def get_form(self, form_class=None):
        from core.branches import scope_by

        form = super().get_form(form_class)
        for name, lookup in self.form_scopes.items():
            if name in form.fields:
                form.fields[name].queryset = scope_by(form.fields[name].queryset, lookup)
        return form


class AdminOnlyMixin(RoleRequiredMixin, LoginRequiredMixin):
    """
    Mixin وسيط خاص بهذا التطبيق يجمع RoleRequiredMixin (من core) مع
    allowed_roles محصور بـADMIN فقط، تفادياً لتكرار نفس السطر في كل
    View أدناه (وفق قاعدة "تجنب التكرار" في docs/ARCHITECTURE.md).
    """

    allowed_roles = [UserRole.ADMIN]


# ======================= التخصصات =======================
class SpecialtyListView(AdminOnlyMixin, ListView):
    model = Specialty
    template_name = "departments/specialty_list.html"
    context_object_name = "specialties"
    paginate_by = 20


class SpecialtyCreateView(AdminOnlyMixin, SuccessMessageMixin, CreateView):
    model = Specialty
    form_class = SpecialtyForm
    template_name = "departments/specialty_form.html"
    success_url = reverse_lazy("departments:specialty_list")
    success_message = _("تم إضافة التخصص بنجاح.")


class SpecialtyUpdateView(AdminOnlyMixin, SuccessMessageMixin, UpdateView):
    model = Specialty
    form_class = SpecialtyForm
    template_name = "departments/specialty_form.html"
    success_url = reverse_lazy("departments:specialty_list")
    success_message = _("تم تحديث التخصص بنجاح.")


class SpecialtyDeleteView(AdminOnlyMixin, DeleteView):
    model = Specialty
    template_name = "departments/specialty_confirm_delete.html"
    success_url = reverse_lazy("departments:specialty_list")


# ======================= العيادات =======================
class ClinicListView(BranchScopedMixin, AdminOnlyMixin, ListView):
    queryset_lookup = "branch"
    model = Clinic
    template_name = "departments/clinic_list.html"
    context_object_name = "clinics"
    paginate_by = 20


class ClinicCreateView(AdminOnlyMixin, SuccessMessageMixin, CreateView):
    model = Clinic
    form_class = ClinicForm
    template_name = "departments/clinic_form.html"
    success_url = reverse_lazy("departments:clinic_list")
    success_message = _("تم إضافة العيادة بنجاح.")


class ClinicUpdateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, UpdateView):
    queryset_lookup = "branch"
    model = Clinic
    form_class = ClinicForm
    template_name = "departments/clinic_form.html"
    success_url = reverse_lazy("departments:clinic_list")
    success_message = _("تم تحديث العيادة بنجاح.")


# ======================= الأطباء =======================
class DoctorListView(BranchScopedMixin, AdminOnlyMixin, ListView):
    queryset_lookup = "user__branches"
    model = Doctor
    template_name = "departments/doctor_list.html"
    context_object_name = "doctors"
    paginate_by = 20

    def get_queryset(self):
        # select_related وprefetch_related لتقليل عدد استعلامات قاعدة
        # البيانات عند عرض القائمة (كل طبيب يحتاج user وقد يحتاج
        # specialties وclinics)، تحسين أداء بسيط لا يضر ومفيد عملياً.
        return (
            super()
            .get_queryset()
            .select_related("user")
            .prefetch_related("specialties", "clinics")
            .order_by("user__first_name", "user__last_name", "pk")
        )


class DoctorCreateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, CreateView):
    form_scopes = {"user": "branches", "clinics": "branch"}
    """
    ملاحظة مهمة (مكرَّرة هنا عمداً للوضوح عند القراءة المباشرة لهذا
    الملف): هذا الـView ينشئ ملف الطبيب فقط، ويتطلب أن يكون حساب
    المستخدم (accounts.User بدور DOCTOR) موجوداً مسبقاً — تم إنشاؤه
    عبر accounts:staff_create. لا يوجد هنا إنشاء مستخدم مدمج، تماشياً
    مع القرار المسجَّل في departments/forms.py (الدورة 23).
    """

    model = Doctor
    form_class = DoctorForm
    template_name = "departments/doctor_form.html"
    success_url = reverse_lazy("departments:doctor_list")
    success_message = _("تم إنشاء ملف الطبيب بنجاح.")


class DoctorUpdateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, UpdateView):
    queryset_lookup = "user__branches"
    form_scopes = {"user": "branches", "clinics": "branch"}
    model = Doctor
    form_class = DoctorForm
    template_name = "departments/doctor_form.html"
    success_url = reverse_lazy("departments:doctor_list")
    success_message = _("تم تحديث ملف الطبيب بنجاح.")


# ======================= جداول العمل =======================
class WorkScheduleCreateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, CreateView):
    form_scopes = {"doctor": "user__branches", "clinic": "branch"}
    model = WorkSchedule
    form_class = WorkScheduleForm
    template_name = "departments/workschedule_form.html"
    success_url = reverse_lazy("departments:doctor_list")
    success_message = _("تم إضافة جدول العمل بنجاح.")


# ======================= التمريض =======================
class NurseListView(BranchScopedMixin, AdminOnlyMixin, ListView):
    queryset_lookup = "user__branches"
    model = Nurse
    template_name = "departments/nurse_list.html"
    context_object_name = "nurses"
    paginate_by = 20

    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("clinics").order_by("user__first_name", "user__last_name", "pk")


class NurseCreateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, CreateView):
    form_scopes = {"user": "branches", "clinics": "branch"}
    model = Nurse
    form_class = NurseForm
    template_name = "departments/nurse_form.html"
    success_url = reverse_lazy("departments:nurse_list")
    success_message = _("تم ربط حساب الممرض بملفه الوظيفي بنجاح.")


class NurseUpdateView(BranchScopedMixin, AdminOnlyMixin, SuccessMessageMixin, UpdateView):
    queryset_lookup = "user__branches"
    form_scopes = {"user": "branches", "clinics": "branch"}
    model = Nurse
    form_class = NurseForm
    template_name = "departments/nurse_form.html"
    success_url = reverse_lazy("departments:nurse_list")
    success_message = _("تم تحديث ملف الممرض بنجاح.")
