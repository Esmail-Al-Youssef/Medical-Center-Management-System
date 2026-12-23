from django.utils.translation import gettext
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from core.branches import scope
from django.views import View
from django.views.generic import ListView
from django.db.models import Case, When, Value, IntegerField
from core.mixins import RoleRequiredMixin
from accounts.models import UserRole
from .models import CheckIn
from .forms import CheckInForm, TriageForm
from .services import register_arrival, update_checkin

class ReceptionAccessMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.RECEPTIONIST, UserRole.NURSE, UserRole.DOCTOR]

class QueueView(ReceptionAccessMixin, ListView):
    model = CheckIn
    template_name = "reception/queue.html"
    context_object_name = "checkins"
    paginate_by = 40
    def get_queryset(self):
        queryset = scope(CheckIn.objects.select_related("patient", "appointment", "appointment__doctor", "registered_by", "triaged_by"), self.request).filter(status__in=[CheckIn.Status.WAITING, CheckIn.Status.TRIAGED, CheckIn.Status.IN_CONSULTATION])
        if getattr(self.request.user, "role", None) == UserRole.DOCTOR:
            doctor = getattr(self.request.user, "doctor_profile", None)
            queryset = queryset.filter(appointment__doctor=doctor) if doctor else queryset.none()
        return queryset.annotate(priority_rank=Case(When(priority=CheckIn.Priority.EMERGENCY, then=Value(0)), When(priority=CheckIn.Priority.URGENT, then=Value(1)), default=Value(2), output_field=IntegerField())).order_by("priority_rank", "arrived_at")

class CheckInCreateView(RoleRequiredMixin, LoginRequiredMixin, View):
    allowed_roles = [UserRole.ADMIN, UserRole.RECEPTIONIST]
    def get(self, request):
        return render(request, "reception/checkin_form.html", {"form": CheckInForm()})
    def post(self, request):
        form = CheckInForm(request.POST)
        if form.is_valid():
            try:
                register_arrival(patient=form.cleaned_data["patient"], appointment=form.cleaned_data["appointment"], chief_complaint=form.cleaned_data["chief_complaint"], registered_by=request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, gettext("تم تسجيل وصول المريض وإضافته إلى قائمة الانتظار."))
                return redirect("reception:queue")
        return render(request, "reception/checkin_form.html", {"form": form})

class CheckInActionView(ReceptionAccessMixin, View):
    http_method_names = ["post"]
    def post(self, request, pk, action):
        checkin = get_object_or_404(scope(CheckIn.objects, request), pk=pk)
        try:
            if action == "triage":
                form = TriageForm(request.POST)
                if not form.is_valid():
                    messages.error(request, gettext("يرجى مراجعة بيانات الفرز."))
                    return redirect("reception:queue")
                update_checkin(checkin_id=pk, actor=request.user, target_status=CheckIn.Status.TRIAGED, priority=form.cleaned_data["priority"], triage_notes=form.cleaned_data["triage_notes"])
            elif action == "consultation":
                update_checkin(checkin_id=pk, actor=request.user, target_status=CheckIn.Status.IN_CONSULTATION)
            elif action == "complete":
                update_checkin(checkin_id=pk, actor=request.user, target_status=CheckIn.Status.COMPLETED)
            elif action == "cancel":
                update_checkin(checkin_id=pk, actor=request.user, target_status=CheckIn.Status.CANCELLED)
            else:
                messages.error(request, gettext("الإجراء غير معروف."))
                return redirect("reception:queue")
        except ValidationError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, gettext("تم تحديث سجل وصول المريض."))
        return redirect("reception:queue")
