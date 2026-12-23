from django.core.management.base import BaseCommand

from core import db_guards


class Command(BaseCommand):
    help = "تثبيت triggers القراءة فقط واتساق الملكية في PostgreSQL (آمن للتكرار)."

    def handle(self, *args, **options):
        count = db_guards.install()
        self.stdout.write(self.style.SUCCESS(f"ثُبّتت ضوابط القاعدة على {count} جدولاً."))
