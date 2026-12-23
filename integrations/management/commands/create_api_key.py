"""python manage.py create_api_key "اسم الجهة" --scopes appointments:read,patients:read"""
from django.core.management.base import BaseCommand, CommandError

from integrations.models import ApiKey


def _log_key(obj):
    from medical_records.models import AuditLog

    AuditLog.objects.create(model_name="ApiKey", object_id=str(obj.pk), action=AuditLog.Action.CREATE, hospital=obj.hospital,
                            details=f"إصدار مفتاح API ({obj.prefix}…) بصلاحيات: {obj.scopes}")


class Command(BaseCommand):
    help = "Create an API key (the raw key is shown once)."

    def add_arguments(self, parser):
        parser.add_argument("name")
        parser.add_argument("--scopes", default="appointments:read")
        parser.add_argument("--hospital-id", type=int, required=True, help="معرّف المستشفى (إلزامي)")

    def handle(self, *args, **options):
        from core.models import Hospital

        try:
            hospital = Hospital.objects.get(pk=options["hospital_id"])
        except Hospital.DoesNotExist:
            raise CommandError("المستشفى غير موجود.")
        obj, raw = ApiKey.issue(name=options["name"], scopes=options["scopes"], hospital=hospital)
        _log_key(obj)
        self.stdout.write(f"Key for '{obj.name}' (save it now, it will not be shown again):\n{raw}")
