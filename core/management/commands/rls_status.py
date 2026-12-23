from django.core.management.base import BaseCommand, CommandError

from core import rls


class Command(BaseCommand):
    help = "تقرير RLS الحقيقي من القاعدة (يُشغَّل بدور التطبيق). يفشل (رمز خروج ≠ 0) إن لم تكن فعّالة."

    def handle(self, *args, **opts):
        st = rls.status()
        for key, val in st.items():
            self.stdout.write(f"{key}: {val}")
        if not st.get("effective"):
            raise CommandError("RLS غير فعّالة لهذا الاتصال (دور يتجاوزها/مالك للجداول/جداول بلا سياسة/ليست PostgreSQL).")
        self.stdout.write(self.style.SUCCESS("RLS فعّالة لهذا الاتصال (التغطية الجزئية مذكورة في uncovered_models)."))
