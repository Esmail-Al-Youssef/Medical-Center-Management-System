"""
عضوية المستخدم في المستشفى.

القواعد:
- المستخدم عضو في مستشفى واحد فقط (OneToOne).
- مدير أساسي واحد على الأكثر لكل مستشفى (قيد فريد جزئي)، ومساعدون وموظفون بلا حد.
- تعيين الموظف على الفروع يبقى عبر `User.branches` (مصدر الحقيقة الوحيد)، ويتحقق `tenancy.signals` من أن كل فرع معيَّن
  يتبع مستشفى المستخدم نفسه. لا تعيين = لا وصول (باستثناء المستشفى ذي الفرع النشط الواحد).
"""

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class MembershipRole(models.TextChoices):
    PRIMARY = "PRIMARY", "مدير أساسي"
    ASSISTANT = "ASSISTANT", "مدير مساعد"
    STAFF = "STAFF", "موظف"


class HospitalMembership(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hospital_membership",
        verbose_name="المستخدم",
    )
    hospital = models.ForeignKey(
        "core.Hospital",
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name="المستشفى",
    )
    role = models.CharField(
        max_length=10, choices=MembershipRole.choices, default=MembershipRole.STAFF, verbose_name="الصفة في المستشفى"
    )

    class Meta:
        verbose_name = "عضوية مستشفى"
        verbose_name_plural = "عضويات المستشفيات"
        constraints = [
            models.UniqueConstraint(
                fields=["hospital"],
                condition=models.Q(role="PRIMARY"),
                name="tenancy_single_primary_per_hospital",
            ),
        ]

    def __str__(self):
        return f"{self.user} @ {self.hospital} ({self.get_role_display()})"
