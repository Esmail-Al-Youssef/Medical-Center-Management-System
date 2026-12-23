from contextlib import ExitStack

from django.core.exceptions import PermissionDenied

from core.branches import user_is_branch_admin

from . import guard
from .models import State, Subscription

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# استثناءات «قراءة فقط» (سياسة مقترحة، تنتظر اعتماد المالك M-11): الدخول/الخروج، كلمة المرور، 2FA، الملف الشخصي، اللغة، صفحة الاشتراك.
EXEMPT_PREFIXES = ("/accounts/login/", "/accounts/logout/", "/accounts/password-", "/accounts/2fa/", "/accounts/profile/", "/i18n/", "/subscription/")


class SubscriptionMiddleware:
    """يضبط حالة اشتراك مستشفى الطلب. عند «قراءة فقط»: (1) يرفض الطرق غير الآمنة خارج المسارات المعفاة، و(2) يركّب حارس SQL مركزياً
    يرفض أي كتابة (update/bulk_*/raw…) على جداول غير مسموحة حتى لو وصلت من مسار آخر. مالك المنصة لا سياق مستشفى له هنا."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        guard.set_read_only_hospitals(())
        request.subscription_state = None
        try:
            with ExitStack() as stack:
                user = getattr(request, "user", None)
                hospital = getattr(request, "hospital", None)
                if user is not None and user.is_authenticated and hospital is not None and not user_is_branch_admin(user):
                    sub = Subscription.objects.filter(hospital=hospital).first()
                    state = sub.state() if sub is not None else State.READ_ONLY  # بلا اشتراك = قراءة فقط
                    request.subscription_state = state
                    if state == State.READ_ONLY:
                        guard.set_read_only_hospitals([hospital.pk])
                        stack.enter_context(guard.read_only_scope())
                        if request.method not in SAFE_METHODS and not request.path.startswith(EXEMPT_PREFIXES):
                            raise PermissionDenied("اشتراك المستشفى منتهٍ: النظام بوضع القراءة فقط.")
                return self.get_response(request)
        finally:
            guard.set_read_only_hospitals(())
