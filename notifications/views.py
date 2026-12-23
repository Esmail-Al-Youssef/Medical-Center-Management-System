"""
عروض تطبيق notifications.

لا يوجد RoleRequiredMixin هنا — كل مستخدم مسجَّل دخوله يرى إشعاراته
هو فقط (نطاق مقيَّد تلقائياً عبر get_queryset، وليس عبر دور محدَّد)،
لأن الإشعارات ملك شخصي لكل مستخدم بغض النظر عن دوره الوظيفي.
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import ListView
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST

from .models import Notification


class NotificationListView(LoginRequiredMixin, ListView):
    model = Notification
    template_name = "notifications/notification_list.html"
    context_object_name = "notifications"
    paginate_by = 20

    def get_queryset(self):
        """
        تقييد النطاق هنا مباشرة عبر get_queryset() العادي (وليس
        OwnedRecordMixin من core) لأن المنطق هنا بسيط جداً (المستخدم
        يرى إشعاراته فقط، لا تفرع حسب دور) — استخدام Mixin مصمَّم
        لتقييد معقَّد حسب الدور هنا كان سيكون تعقيداً بلا داعٍ.
        """
        return Notification.objects.filter(user=self.request.user)


@login_required
@require_POST
def mark_as_read(request, pk):
    """
    عرض وظيفي بسيط (function-based view، وليس Class-based) لأنه
    يؤدي عملية واحدة فورية بلا فورم ولا قالب خاص به — POST يعلّم
    الإشعار كمقروء ويُعيد التوجيه فوراً، بلا حاجة لتعقيد CreateView/
    UpdateView لعملية بهذه البساطة.
    """
    notification = get_object_or_404(Notification, pk=pk, user=request.user)
    notification.is_read = True
    notification.save(update_fields=["is_read"])
    return redirect(reverse("notifications:notification_list"))
