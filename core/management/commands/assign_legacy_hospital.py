"""يربط الفروع التي بلا مستشفى بمستشفى يحدده المالك صراحةً (اسم من إدخاله، لا قيم مفترضة)."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Branch, Hospital


class Command(BaseCommand):
    help = "ربط الفروع القديمة بلا مستشفى بمستشفى محدد صراحةً. لا يحذف ولا يدمج ولا يخمّن."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="اسم المستشفى (ينشأ إن لم يوجد بالاسم نفسه تماماً)")
        parser.add_argument("--governorate", default="", help="رمز المحافظة (اختياري)")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **opts):
        name = opts["name"].strip()
        if not name:
            raise CommandError("اسم المستشفى مطلوب.")
        orphans = Branch.objects.filter(hospital__isnull=True)
        count = orphans.count()
        if opts["dry_run"]:
            self.stdout.write(f"سيُربط {count} فرع بالمستشفى «{name}» (محاكاة، لم يتغير شيء).")
            return
        with transaction.atomic():
            hospital, created = Hospital.objects.get_or_create(name=name, defaults={"governorate": opts["governorate"]})
            orphans.update(hospital=hospital)
        self.stdout.write(self.style.SUCCESS(f"رُبط {count} فرع بالمستشفى «{hospital.name}» ({'أُنشئ' if created else 'موجود'})."))
