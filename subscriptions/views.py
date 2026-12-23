from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views import View

from core.branches import user_is_branch_manager

from .models import PaymentStatus, Subscription, SubscriptionEvent, SubscriptionPayment


class MySubscriptionView(LoginRequiredMixin, View):
    """مدير المستشفى: يرى حالة اشتراكه ويرسل طلب دفعة يدوية (معلّقة حتى يؤكدها مالك المنصة)."""

    template_name = "subscriptions/my_subscription.html"

    def _context(self, request, form=None):
        from platform_console.forms import PaymentRequestForm

        hospital = getattr(request, "hospital", None)
        sub = Subscription.objects.filter(hospital=hospital).first() if hospital else None
        return {
            "hospital": hospital, "sub": sub, "state": sub.state() if sub else "READ_ONLY",
            "payments": SubscriptionPayment.objects.filter(subscription=sub).select_related("plan") if sub else [],
            "form": form or PaymentRequestForm(),
        }

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not user_is_branch_manager(request.user):
            raise PermissionDenied(_("هذه الصفحة لمدير المستشفى."))
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        from platform_console.forms import PaymentRequestForm

        ctx = self._context(request)
        if ctx["sub"] is None:
            raise PermissionDenied
        form = PaymentRequestForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self._context(request, form))
        data = form.cleaned_data
        price = data["plan"].prices.get(currency=data["currency"])  # السعر من الخادم لا من المتصفح
        pending = SubscriptionPayment.objects.filter(subscription=ctx["sub"], status=PaymentStatus.PENDING).count()
        if pending >= 3:
            messages.error(request, _("لديك دفعات معلّقة كثيرة؛ انتظر تأكيدها."))
            return redirect("subscriptions:my_subscription")
        payment = SubscriptionPayment.objects.create(
            subscription=ctx["sub"], plan=data["plan"], currency=data["currency"], amount=price.amount,
            reference=data["reference"], note=data["note"], created_by=request.user,
        )
        SubscriptionEvent.record(ctx["hospital"], "PAYMENT_REQUESTED", request.user, f"#{payment.pk}")
        messages.success(request, _("أُرسل طلب الدفع وسيؤكده مالك المنصة."))
        return redirect("subscriptions:my_subscription")
