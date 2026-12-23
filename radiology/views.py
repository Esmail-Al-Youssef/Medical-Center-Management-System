from django.utils.translation import gettext
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from core.branches import scope_current
from django.views import View
from django.views.generic import ListView
from core.mixins import RoleRequiredMixin
from accounts.models import UserRole
from .models import RadiologyOrder
from .forms import RadiologyOrderForm, RadiologyReportForm, RadiologyAttachmentForm
from .services import create_radiology_order, transition_radiology_order, upload_radiology_attachment

class RadiologyAccessMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.DOCTOR, "RADIOLOGY_TECHNICIAN"]

class RadiologyOrderListView(RadiologyAccessMixin, ListView):
    model = RadiologyOrder
    template_name = "radiology/order_list.html"
    context_object_name = "orders"
    paginate_by = 25
    def get_queryset(self):
        qs = scope_current(RadiologyOrder.objects.select_related("patient", "visit", "requested_by", "assigned_to")).order_by("status", "-created_at")
        if getattr(self.request.user, "role", None) == UserRole.DOCTOR:
            doctor = getattr(self.request.user, "doctor_profile", None)
            if doctor is None:
                return qs.none()
            qs = qs.filter(visit__doctor=doctor) | qs.filter(requested_by=self.request.user)
        return qs

class RadiologyOrderCreateView(RoleRequiredMixin, LoginRequiredMixin, View):
    allowed_roles = [UserRole.ADMIN, UserRole.DOCTOR]
    def get(self, request):
        return render(request, "radiology/order_form.html", {"form": RadiologyOrderForm(user=request.user)})
    def post(self, request):
        form = RadiologyOrderForm(request.POST, user=request.user)
        if form.is_valid():
            try:
                create_radiology_order(patient=form.cleaned_data["patient"], visit=form.cleaned_data["visit"], modality=form.cleaned_data["modality"], body_site=form.cleaned_data["body_site"], clinical_indication=form.cleaned_data["clinical_indication"], requested_by=request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, gettext("تم إنشاء طلب الأشعة بنجاح."))
                return redirect("radiology:order_list")
        return render(request, "radiology/order_form.html", {"form": form})

class RadiologyOrderActionView(RadiologyAccessMixin, View):
    http_method_names = ["post"]
    def post(self, request, pk, action):
        order = get_object_or_404(scope_current(RadiologyOrder.objects.all()), pk=pk)
        try:
            if action == "start":
                transition_radiology_order(order_id=pk, target_status=RadiologyOrder.Status.IN_PROGRESS, actor=request.user)
            elif action == "complete":
                form = RadiologyReportForm(request.POST)
                if not form.is_valid():
                    messages.error(request, gettext("يرجى إدخال تقرير الأشعة."))
                    return redirect("radiology:order_list")
                transition_radiology_order(order_id=pk, target_status=RadiologyOrder.Status.COMPLETED, actor=request.user, report=form.cleaned_data["report"])
            elif action == "upload":
                form = RadiologyAttachmentForm(request.POST, request.FILES)
                if not form.is_valid():
                    messages.error(request, gettext("يرجى اختيار ملف صالح للرفع."))
                    return redirect("radiology:order_list")
                upload_radiology_attachment(
                    order_id=pk, uploaded_file=form.cleaned_data["attachment"],
                    actor=request.user,
                )
            elif action == "cancel":
                transition_radiology_order(order_id=pk, target_status=RadiologyOrder.Status.CANCELLED, actor=request.user)
            else:
                messages.error(request, gettext("الإجراء غير معروف."))
                return redirect("radiology:order_list")
        except ValidationError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, gettext("تم تحديث طلب الأشعة."))
        return redirect("radiology:order_list")


class RadiologyFileDownloadView(RadiologyAccessMixin, View):
    """Serve a radiology attachment only after checking the order's access scope.

    Files are always downloaded as attachments and are never exposed through
    the public /media/ URL. The reverse proxy deliberately blocks that path.
    """

    def get(self, request, pk):
        queryset = scope_current(RadiologyOrder.objects.select_related("patient", "visit", "requested_by"))
        role = getattr(request.user, "role", None)
        if role == UserRole.DOCTOR:
            doctor = getattr(request.user, "doctor_profile", None)
            if doctor is None:
                queryset = queryset.none()
            else:
                from django.db.models import Q
                queryset = queryset.filter(
                    Q(visit__doctor=doctor) | Q(requested_by=request.user)
                )
        elif role == "RADIOLOGY_TECHNICIAN":
            queryset = queryset.filter(assigned_to=request.user)

        order = get_object_or_404(queryset, pk=pk)
        if not order.image_file:
            raise Http404(gettext("لا يوجد ملف مرفق لطلب الأشعة هذا."))

        from core.audit import audit

        audit(request, model_name="RadiologyOrder", object_id=order.pk, action="VIEW",
              details="تنزيل مرفق أشعة", hospital=getattr(request, "hospital", None))
        file_handle = order.image_file.open("rb")
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=Path(order.image_file.name).name,
            content_type="application/octet-stream",
        )
        response["Cache-Control"] = "private, no-store, max-age=0"
        response["Pragma"] = "no-cache"
        response["X-Content-Type-Options"] = "nosniff"
        return response
