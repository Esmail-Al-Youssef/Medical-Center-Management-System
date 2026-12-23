import logging
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from core.branches import user_is_branch_admin
from core.models import Branch, Hospital
from subscriptions.models import PaymentStatus, Plan, Subscription, SubscriptionEvent, SubscriptionPayment
from tenancy.models import HospitalMembership, MembershipRole

from .forms import BranchStepForm, HospitalStepForm, ManagerStepForm, PlanForm, PlanStepForm

User = get_user_model()
WIZARD_KEY = "mc_hospital_wizard"


class OwnerOnly(LoginRequiredMixin):
    """مالك المنصة فقط (مدير النظام الأساسي). أي دور آخر = 403 على الخادم."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not user_is_branch_admin(request.user):
            raise PermissionDenied(_("هذه الصفحة لمالك المنصة فقط."))
        return super().dispatch(request, *args, **kwargs)


class OverviewView(OwnerOnly, TemplateView):
    template_name = "platform_console/overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rows = []
        primaries = {m.hospital_id: m.user for m in HospitalMembership.objects.filter(role=MembershipRole.PRIMARY).select_related("user")}
        for hospital in Hospital.objects.select_related("subscription").order_by("name"):
            sub = getattr(hospital, "subscription", None)
            rows.append({
                "hospital": hospital, "sub": sub, "state": sub.state() if sub else "READ_ONLY",
                "primary": primaries.get(hospital.pk),
                "pending": SubscriptionPayment.objects.filter(subscription__hospital=hospital, status=PaymentStatus.PENDING).count(),
            })
        from .stats import hospital_counts, platform_totals

        counts = hospital_counts()
        for r in rows:
            hid = r["hospital"].pk
            for key in ("branches", "staff", "patients", "appointments", "doctors"):
                r[key] = counts[key].get(hid, 0)
        context["rows"] = rows
        context["pending_total"] = sum(r["pending"] for r in rows)
        context["totals"] = {
            "hospitals": len(rows),
            "branches": sum(r["branches"] for r in rows),
            "staff": sum(r["staff"] for r in rows),
            "patients": sum(r["patients"] for r in rows),
            "doctors": sum(r["doctors"] for r in rows),
            "appointments": sum(r["appointments"] for r in rows),
            "active_subs": sum(1 for r in rows if r["state"] in ("ACTIVE", "TRIAL", "GRACE")),
            "suspended_subs": sum(1 for r in rows if r["state"] == "READ_ONLY"),
            **platform_totals(rows),
        }
        from medical_records.models import AuditLog

        context["recent_activity"] = AuditLog.objects.filter(model_name="PlatformOwnerAction").select_related("hospital", "performed_by").order_by("-created_at")[:10]
        return context


class WizardView(OwnerOnly, View):
    """إنشاء مستشفى بخمس خطوات؛ لا يُنشأ شيء قبل التأكيد، والإنشاء كله في معاملة واحدة."""

    STEPS = {1: HospitalStepForm, 2: ManagerStepForm, 3: BranchStepForm, 4: PlanStepForm}

    def _state(self, request):
        return request.session.setdefault(WIZARD_KEY, {})

    def get(self, request, step=1):
        if step == 5:
            data = self._state(request)
            if not all(k in data for k in ("s1", "s2", "s3", "s4")):
                return redirect("platform_console:wizard", step=1)
            plan = Plan.objects.filter(pk=data["s4"].get("plan")).first()
            return render(request, "platform_console/wizard_review.html", {"step": 5, "data": data, "plan": plan})
        form = self.STEPS[step]()
        if step == 3 and "s1" in self._state(request):
            form.initial["branch_name"] = f"{self._state(request)['s1']['name']} - الفرع الرئيسي"
        return render(request, "platform_console/wizard_step.html", {"step": step, "form": form})

    def post(self, request, step=1):
        data = self._state(request)
        if step == 5:
            return self._create(request, data)
        form = self.STEPS[step](request.POST)
        if not form.is_valid():
            return render(request, "platform_console/wizard_step.html", {"step": step, "form": form})
        cleaned = {k: (v.pk if hasattr(v, "pk") else v) for k, v in form.cleaned_data.items()}
        if step == 2:
            cleaned["password_hash"] = make_password(cleaned.pop("password1"))  # لا نخزن كلمة المرور الخام
            cleaned.pop("password2")
        data[f"s{step}"] = cleaned
        request.session.modified = True
        return redirect("platform_console:wizard", step=step + 1)

    def _create(self, request, data):
        if not all(k in data for k in ("s1", "s2", "s3", "s4")):
            return redirect("platform_console:wizard", step=1)
        s1, s2, s3, s4 = data["s1"], data["s2"], data["s3"], data["s4"]
        try:
            with transaction.atomic():
                hospital = Hospital.objects.create(
                    name=s1["name"], name_en=s1.get("name_en", ""), governorate=s1["governorate"],
                    address=s1.get("address", ""), phone=s1.get("phone", ""),
                )
                branch = Branch.objects.create(
                    name=s3["branch_name"], hospital=hospital, is_main=True, governorate=hospital.governorate,
                    address=hospital.address, phone=hospital.phone,
                )
                # الكتالوجات تبدأ فارغة: لا نسخ من مستشفى آخر (قرار أمني؛ النسخ الاختياري لاحقاً بموافقة وتسجيل).
                manager = User(
                    username=s2["username"], first_name=s2["first_name"], last_name=s2["last_name"],
                    phone_number=s2["phone_number"], role="ADMIN", is_branch_manager=True, is_active=True,
                    password=s2["password_hash"], must_change_password=True,
                )
                manager.save()
                HospitalMembership.objects.update_or_create(user=manager, defaults={"hospital": hospital, "role": MembershipRole.PRIMARY})
                manager.branches.set([branch])
                sub = Subscription.objects.filter(hospital=hospital).first()
                if sub is None:
                    raise RuntimeError("no subscription created for the new hospital")
                plan = Plan.objects.filter(pk=s4.get("plan")).first()
                if plan:
                    sub.plan = plan
                    sub.save(update_fields=["plan", "updated_at"])
                SubscriptionEvent.record(hospital, "HOSPITAL_CREATED", request.user, f"مدير أساسي: {manager.username}")
        except Exception:
            logging.getLogger("mcms.security").exception("hospital wizard creation failed")
            messages.error(request, _("تعذّر إنشاء المستشفى؛ لم يُحفظ شيء. راجع البيانات وأعد المحاولة."))
            return redirect("platform_console:wizard", step=1)
        request.session.pop(WIZARD_KEY, None)
        messages.success(request, _("تم إنشاء المستشفى وبدأت تجربته المجانية."))
        return redirect("platform_console:hospital_detail", pk=hospital.pk)


class HospitalDetailView(OwnerOnly, TemplateView):
    template_name = "platform_console/hospital_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        hospital = get_object_or_404(Hospital, pk=self.kwargs["pk"])
        sub = Subscription.objects.filter(hospital=hospital).first()
        context.update({
            "hospital": hospital, "sub": sub, "state": sub.state() if sub else "READ_ONLY",
            "payments": SubscriptionPayment.objects.filter(subscription__hospital=hospital).select_related("plan"),
            "events": SubscriptionEvent.objects.filter(hospital=hospital)[:30],
            "branches": hospital.branches.order_by("-is_main", "name"),
            "members": HospitalMembership.objects.filter(hospital=hospital).exclude(role=MembershipRole.STAFF).select_related("user"),
            "staff_count": HospitalMembership.objects.filter(hospital=hospital, role=MembershipRole.STAFF).count(),
        })
        return context


class PaymentDecisionView(OwnerOnly, View):
    http_method_names = ["post"]

    def post(self, request, pk, decision):
        payment = get_object_or_404(SubscriptionPayment, pk=pk)
        try:
            if decision == "confirm":
                payment.confirm(request.user, days=request.POST.get("days") or None)
                messages.success(request, _("تم تأكيد الدفعة وتمديد الاشتراك."))
            elif decision == "reject":
                payment.reject(request.user, request.POST.get("note", ""))
                messages.success(request, _("تم رفض الدفعة."))
            else:
                raise PermissionDenied
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        return redirect("platform_console:hospital_detail", pk=payment.subscription.hospital_id)


class SuspendView(OwnerOnly, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        sub = get_object_or_404(Subscription, hospital_id=pk)
        sub.suspended = not sub.suspended
        sub.save(update_fields=["suspended", "updated_at"])
        SubscriptionEvent.record(sub.hospital, "SUSPENDED" if sub.suspended else "RESUMED", request.user)
        return redirect("platform_console:hospital_detail", pk=pk)


class StartTrialView(OwnerOnly, View):
    """المالك يقرر بدء التجربة المجانية (مرة واحدة) لمستشفى قائم بحالة «بحاجة لمراجعة»."""

    http_method_names = ["post"]

    def post(self, request, pk):
        sub = get_object_or_404(Subscription, hospital_id=pk)
        try:
            sub.start_trial(request.user)
            messages.success(request, _("بدأت التجربة المجانية لهذا المستشفى."))
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        return redirect("platform_console:hospital_detail", pk=pk)


class SwitchHospitalView(OwnerOnly, View):
    """دخول المالك إلى مستشفى (POST): يتحقق أنه موجود وفعّال، يثبّته في الجلسة، ويمسح سياق الفرع السابق."""

    http_method_names = ["post"]

    def post(self, request, pk):
        from core.audit import audit
        from core.branches import set_owner_context

        hospital = Hospital.objects.filter(pk=pk, is_active=True).first()
        if hospital is None:
            messages.error(request, _("المستشفى غير موجود أو غير فعّال."))
            return redirect("platform_console:overview")
        set_owner_context(request, hospital)
        audit(request, model_name="PlatformOwnerContext", object_id=hospital.pk, action="VIEW", details="enter hospital", hospital=hospital)
        return redirect("dashboard:home")


class LeaveHospitalView(OwnerOnly, View):
    """العودة للوحة المنصة (POST): يمسح المستشفى والفرع من الجلسة."""

    http_method_names = ["post"]

    def post(self, request):
        from core.audit import audit
        from core.branches import clear_owner_context

        previous = getattr(request, "hospital", None)
        clear_owner_context(request)
        audit(request, model_name="PlatformOwnerContext", object_id=getattr(previous, "pk", ""), action="VIEW", details="leave hospital", hospital=previous)
        return redirect("platform_console:overview")


class PlanListView(OwnerOnly, TemplateView):
    template_name = "platform_console/plan_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["plans"] = Plan.objects.prefetch_related("prices")
        return context


class PlanSaveView(OwnerOnly, View):
    template_name = "platform_console/plan_form.html"

    def _obj(self, pk):
        return get_object_or_404(Plan, pk=pk) if pk else None

    def get(self, request, pk=None):
        return render(request, self.template_name, {"form": PlanForm(instance=self._obj(pk))})

    def post(self, request, pk=None):
        form = PlanForm(request.POST, instance=self._obj(pk))
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        with transaction.atomic():
            form.save()
        messages.success(request, _("تم حفظ الباقة."))
        return redirect("platform_console:plan_list")
