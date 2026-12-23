from django.core.management.base import BaseCommand, CommandError

from core import rls


class Command(BaseCommand):
    help = "تثبيت سياسات RLS (يُشغَّل بدور المالك/الهجرات، لا بدور التطبيق). لا ينشئ أدواراً ولا كلمات مرور."

    def add_arguments(self, parser):
        parser.add_argument("--app-role", help="دور التطبيق (موجود مسبقاً، ليس superuser/BYPASSRLS) لمنحه الصلاحيات الأساسية.")

    def handle(self, *args, **opts):
        try:
            res = rls.install(app_role=opts.get("app_role"))
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.WARNING(
            f"ثُبّتت سياسات RLS على {res['installed']} جدولاً. الفعالية غير مثبتة حتى يُنفَّذ: manage.py rls_status بدور التطبيق."
        ))
