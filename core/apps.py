from django.apps import AppConfig


class CoreConfig(AppConfig):
    """
    تطبيق core: الوظائف المشتركة بين كل التطبيقات الأخرى (نموذج
    TimeStampedModel، Mixins الصلاحيات). لا يحتوي نماذج بيانات خاصة
    به تُنشئ جداول في قاعدة البيانات بذاتها في هذه المرحلة، لذلك لا
    migrations متوقعة منه حالياً إلا إذا أُضيفت لاحقاً نماذج فعلية
    (مثل AuditLog عام) وفق قرار معماري موثَّق.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "الأدوات المشتركة"

    def ready(self):
        from . import security_logging  # noqa: F401  (يربط إشارات تسجيل أحداث الدخول)
        from django.db.models.signals import post_delete, post_save

        from . import permissions
        from .models import RoleModuleAccess

        def _invalidate(**_kwargs):
            permissions.clear_cache()

        post_save.connect(_invalidate, sender=RoleModuleAccess, weak=False, dispatch_uid="mcms-role-access-save")
        post_delete.connect(_invalidate, sender=RoleModuleAccess, weak=False, dispatch_uid="mcms-role-access-delete")

        from django.db.models.signals import pre_save

        from .branches import stamp_branch

        for label in ("appointments.Appointment", "reception.CheckIn", "billing.Invoice", "accounting.CashSession", "patients.Patient",
                      "departments.Clinic", "medical_records.Visit", "laboratory.LabOrder", "radiology.RadiologyOrder",
                      "referrals.Referral", "followups.FollowUp", "pharmacy.Prescription", "pharmacy.StockBatch",
                      "pharmacy.PurchaseOrder", "pharmacy.Supplier", "departments.Specialty", "laboratory.LabTest",
                      "pharmacy.Medication"):
            pre_save.connect(stamp_branch, sender=label, weak=False, dispatch_uid="mcms-stamp-branch-" + label)

        from django.db.models.signals import post_migrate

        from .db_guards import post_migrate_install

        post_migrate.connect(post_migrate_install, weak=False, dispatch_uid="mcms-db-guards")
