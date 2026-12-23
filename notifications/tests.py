"""
اختبارات تطبيق notifications. تحذير معتاد: مكتوبة، غير مُشغَّلة فعلياً.
تُشغَّل عبر: python manage.py test notifications
"""
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User, UserRole

from .models import NotificationType
from .services import create_notification


class NotificationServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="notify_test", password="Pass123!", role=UserRole.DOCTOR)

    def test_create_notification_sets_internal_true_external_false(self):
        """
        جوهر اختبارات هذا التطبيق: يتحقق فعلياً من الفارق الموثَّق في
        models.py (الدورة 74) بين الإنشاء الداخلي (دائماً True) والإرسال
        الخارجي (دائماً False في هذا الإصدار) — وليس فقط أن الإشعار أُنشئ.
        """
        notification = create_notification(
            user=self.user, notification_type=NotificationType.GENERAL, message="رسالة تجريبية"
        )
        self.assertTrue(notification.is_sent_internally)
        self.assertFalse(notification.is_sent_externally)
        self.assertFalse(notification.is_read)

    def test_create_notification_extracts_related_object_info(self):
        """يتحقق أن related_object يُستخرَج منه model_name وpk تلقائياً (الدورة 75)."""
        # نستخدم self.user نفسه ككائن مرتبط تجريبي (أي نموذج Django يعمل)
        notification = create_notification(
            user=self.user, notification_type=NotificationType.GENERAL, message="رسالة", related_object=self.user
        )
        self.assertEqual(notification.related_model_name, "User")
        self.assertEqual(notification.related_object_id, str(self.user.pk))


class NotificationViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user1 = User.objects.create_user(username="user1_notif", password="Pass123!", role=UserRole.DOCTOR)
        self.user2 = User.objects.create_user(username="user2_notif", password="Pass123!", role=UserRole.DOCTOR)
        self.notification = create_notification(
            user=self.user1, notification_type=NotificationType.GENERAL, message="إشعار user1"
        )

    def test_user_sees_only_own_notifications(self):
        create_notification(user=self.user2, notification_type=NotificationType.GENERAL, message="إشعار user2")
        self.client.login(username="user1_notif", password="Pass123!")
        response = self.client.get(reverse("notifications:notification_list"))
        self.assertEqual(list(response.context["notifications"]), [self.notification])

    def test_user_cannot_mark_another_users_notification_as_read(self):
        """
        جوهر اختبار الأمان: يتحقق من أن get_object_or_404(..., user=request.user)
        في mark_as_read (الدورة 76) يمنع فعلياً مستخدماً من تعليم إشعار
        شخص آخر كمقروء، حتى لو خمَّن الـpk الصحيح.
        """
        self.client.login(username="user2_notif", password="Pass123!")
        response = self.client.post(
            reverse("notifications:mark_as_read", kwargs={"pk": self.notification.pk})
        )
        self.assertEqual(response.status_code, 404)
        self.notification.refresh_from_db()
        self.assertFalse(self.notification.is_read)

    def test_owner_can_mark_own_notification_as_read(self):
        self.client.login(username="user1_notif", password="Pass123!")
        self.client.post(reverse("notifications:mark_as_read", kwargs={"pk": self.notification.pk}))
        self.notification.refresh_from_db()
        self.assertTrue(self.notification.is_read)


class NotificationReadEndpointSecurityTests(TestCase):
    def test_anonymous_user_cannot_mark_notification_read(self):
        user = User.objects.create_user(username="private_notif", password="Pass123!", role="DOCTOR")
        notification = create_notification(user=user, notification_type=NotificationType.GENERAL, message="خاص")
        response = self.client.post(reverse("notifications:mark_as_read", kwargs={"pk": notification.pk}))
        self.assertEqual(response.status_code, 302)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_get_is_not_allowed_for_mark_as_read(self):
        user = User.objects.create_user(username="private_notif_get", password="Pass123!", role="DOCTOR")
        notification = create_notification(user=user, notification_type=NotificationType.GENERAL, message="خاص")
        self.client.login(username="private_notif_get", password="Pass123!")
        response = self.client.get(reverse("notifications:mark_as_read", kwargs={"pk": notification.pk}))
        self.assertEqual(response.status_code, 405)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)


class NotificationFanOutTests(TestCase):
    """_notify: يوزّع بعد الـ commit، بلا تكرار لغير المقروء، ويتجاوز المستخدمين الفارغين."""

    def setUp(self):
        self.pharmacists = [
            User.objects.create_user(username=f"ph{i}", password="Pass123!", role=UserRole.PHARMACIST) for i in range(2)
        ]
        self.related = self.pharmacists[0]

    def test_fan_out_and_dedupe(self):
        from . import signals
        from .models import Notification

        with self.captureOnCommitCallbacks(execute=True):
            signals._notify(self.pharmacists + [None], NotificationType.GENERAL, "نقص مخزون", self.related)
        self.assertEqual(Notification.objects.filter(message="نقص مخزون").count(), 2)
        with self.captureOnCommitCallbacks(execute=True):
            signals._notify(self.pharmacists, NotificationType.GENERAL, "نقص مخزون", self.related)
        self.assertEqual(Notification.objects.filter(message="نقص مخزون").count(), 2)  # لا تكرار
        Notification.objects.filter(user=self.pharmacists[0]).update(is_read=True)
        with self.captureOnCommitCallbacks(execute=True):
            signals._notify(self.pharmacists, NotificationType.GENERAL, "نقص مخزون", self.related)
        self.assertEqual(Notification.objects.filter(message="نقص مخزون").count(), 3)  # المقروء يسمح بإشعار جديد

    def test_users_with_role_only_active(self):
        from . import signals

        self.pharmacists[1].is_active = False
        self.pharmacists[1].save(update_fields=["is_active"])
        self.assertEqual([u.pk for u in signals._users_with_role(UserRole.PHARMACIST)], [self.pharmacists[0].pk])

    def test_unread_badge_context(self):
        from .models import Notification

        create_notification(user=self.related, notification_type=NotificationType.GENERAL, message="x")
        self.client.force_login(self.related)
        response = self.client.get(reverse("notifications:notification_list"))
        self.assertEqual(response.context["unread_notifications_count"], 1)
        self.assertEqual(Notification.objects.filter(user=self.related, is_read=False).count(), 1)
