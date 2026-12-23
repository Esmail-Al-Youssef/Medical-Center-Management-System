"""يعطّل التحقق بخطوتين لمستخدم فقد هاتفه (ينفّذه مدير الخادم): python manage.py disable_2fa USERNAME"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Disable two-factor authentication for a user (lost device)."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        try:
            user = User.objects.get(username=options["username"])
        except User.DoesNotExist as exc:
            raise CommandError("user not found") from exc
        user.totp_enabled, user.totp_secret, user.totp_recovery = False, "", ""
        user.save(update_fields=["totp_enabled", "totp_secret", "totp_recovery"])
        self.stdout.write(f"2FA disabled for {user.username}")
