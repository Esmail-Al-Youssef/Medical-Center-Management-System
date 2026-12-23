"""يعيّن المالك المدير الأساسي لمستشفى صراحةً (لا اختيار تلقائي بالأقدمية)."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from core.models import Branch, Hospital
from tenancy.models import HospitalMembership, MembershipRole


class Command(BaseCommand):
    help = "تعيين المدير الأساسي لمستشفى (واحد فقط لكل مستشفى). يتطلب اسم مستخدم دور ADMIN ومدير فرع."

    def add_arguments(self, parser):
        parser.add_argument("--hospital-id", type=int, required=True)
        parser.add_argument("--username", required=True)

    def handle(self, *args, **opts):
        hospital = Hospital.objects.filter(pk=opts["hospital_id"]).first()
        user = User.objects.filter(username=opts["username"]).first()
        if hospital is None or user is None:
            raise CommandError("مستشفى أو مستخدم غير موجود.")
        if user.role != "ADMIN" or not user.is_branch_manager or user.is_superuser:
            raise CommandError("المدير الأساسي يجب أن يكون حساب مدير مستشفى (ADMIN + مدير فرع) وليس مالك المنصة.")
        other = HospitalMembership.objects.filter(hospital=hospital, role=MembershipRole.PRIMARY).exclude(user=user).first()
        if other is not None:
            raise CommandError(f"للمستشفى مدير أساسي بالفعل ({other.user.username}). أزل صفته أولاً صراحةً.")
        current = HospitalMembership.objects.filter(user=user).first()
        if current is not None and current.hospital_id != hospital.pk:
            raise CommandError("المستخدم عضو في مستشفى آخر؛ المستخدم ينتمي لمستشفى واحد فقط.")
        with transaction.atomic():
            HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": hospital, "role": MembershipRole.PRIMARY})
            user.branches.add(*Branch.objects.filter(hospital=hospital, is_active=True))
        self.stdout.write(self.style.SUCCESS(f"عُيّن {user.username} مديراً أساسياً للمستشفى {hospital}."))
