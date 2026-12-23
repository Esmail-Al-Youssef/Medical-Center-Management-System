"""مشغّل الاختبارات: يشغّل المجموعة القديمة (520) في «وضع التوافق» مع قاعدة أساس صريحة، والاختبارات الجديدة تُعطّله بـ override_settings.

- القاعدة الأساس (مستشفى «مركز طبي» + فرعه الرئيسي) تُنشأ هنا فقط، في قاعدة الاختبار، وليست جزءاً من الهجرات ولا الإنتاج.
- MCMS_STRICT_TESTS=1 يشغّل في الوضع الآمن (مجموعة strict). لا يحقن هذا المشغّل أي مدة اشتراك.
"""
import os

from django.conf import settings
from django.test.runner import DiscoverRunner


class MedicalDiscoverRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        compat = os.environ.get("MCMS_STRICT_TESTS", "0") not in ("1", "true", "yes")
        settings.MCMS_LEGACY_COMPAT = compat
        # تسريع الاختبارات فقط: تجزئة كلمات المرور البطيئة (PBKDF2) تضيّع معظم الوقت عند كل create_user/login.
        # يُطبَّق داخل مشغّل الاختبارات وحده ولا يمسّ إعدادات الإنتاج. لا اختبار يعتمد على خوارزمية بعينها.
        settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
        # لا حقن لمدد الاشتراك هنا: المدة غير معتمدة؛ كل اختبار يضبطها صراحةً بـ override_settings أو يمرّر days.
        settings.MCMS_UNIFIED_RECORD_SHARING_ENABLED = compat  # الاختبارات القديمة/الجديدة تختبر آلية المشاركة؛ الإنتاج معطّل افتراضياً
        if compat:
            _connect_legacy_membership_fixture()

    def setup_databases(self, **kwargs):
        config = super().setup_databases(**kwargs)
        from core.models import Branch, Hospital

        hospital, _ = Hospital.objects.get_or_create(name="مركز طبي", defaults={"governorate": "IDLIB"})
        if not Branch.objects.filter(hospital=hospital).exists():
            Branch.objects.create(name="الفرع الرئيسي", is_main=True, hospital=hospital)
        return config


def _connect_legacy_membership_fixture():
    """تسهيل لاختبارات الانحدار القديمة فقط (مجموعة compat؛ لا يُوصَل في strict ولا في الإنتاج):
    حارس PostgreSQL يرفض تعيين فرع لمستخدم بلا عضوية مستشفى. الاختبارات القديمة كانت تُسند الفروع قبل وجود مفهوم العضوية،
    فيُنشئ هذا التجهيز عضوية STAFF في مستشفى الفرع عند الحاجة قبل الإسناد. لا يمسّ أي حماية: الحارس يبقى كما هو."""
    from django.db.models.signals import m2m_changed

    from accounts.models import User
    from core.models import Branch
    from tenancy.models import HospitalMembership, MembershipRole

    def ensure(sender, instance, action, reverse, pk_set, **kwargs):
        if action != "pre_add" or not pk_set:
            return
        if reverse:  # branch.staff.add(user...)
            hospital_id = getattr(instance, "hospital_id", None)
            if hospital_id is None:
                return
            for uid in pk_set:
                if not HospitalMembership.objects.filter(user_id=uid).exists():
                    HospitalMembership.objects.create(user_id=uid, hospital_id=hospital_id, role=MembershipRole.STAFF)
        else:  # user.branches.add(branch...)
            if HospitalMembership.objects.filter(user_id=instance.pk).exists():
                return
            branch = Branch.objects.filter(pk__in=pk_set, hospital__isnull=False).first()
            if branch is not None:
                HospitalMembership.objects.create(user_id=instance.pk, hospital_id=branch.hospital_id, role=MembershipRole.STAFF)

    m2m_changed.connect(ensure, sender=User.branches.through, dispatch_uid="mcms_legacy_membership_fixture")
