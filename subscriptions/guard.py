"""منع الكتابة عن المستشفى في وضع «قراءة فقط» على كل المسارات: واجهة، API، خلفية، أوامر."""
import re
import threading
from contextlib import ExitStack, contextmanager

from django.core.exceptions import PermissionDenied

_local = threading.local()

GUARDED_LABELS = (
    "appointments.Appointment", "reception.CheckIn", "billing.Invoice", "billing.Payment", "accounting.CashSession",
    "patients.Patient", "medical_records.Visit", "laboratory.LabOrder", "radiology.RadiologyOrder",
    "referrals.Referral", "followups.FollowUp", "pharmacy.Prescription", "pharmacy.StockBatch",
    "pharmacy.PurchaseOrder", "pharmacy.Medication", "departments.Clinic", "departments.Specialty", "laboratory.LabTest",
)


class HospitalReadOnly(PermissionDenied):
    """اشتراك المستشفى منتهٍ: الكتابة ممنوعة والقراءة متاحة."""


# طبقة مركزية على مستوى تنفيذ SQL (لا تعتمد على Signals ولا على قائمة نماذج): أثناء طلب مستشفى «قراءة فقط»
# يُرفض أي INSERT/UPDATE/DELETE على أي جدول ما عدا الجداول المسموح بها صراحةً (جلسات، تسجيل الدخول/كلمة المرور،
# بيانات الاشتراك والدفع الذي يرفعه المستشفى، وسجلات التدقيق التي يجب أن تستمر).
# يشمل QuerySet.update/delete وbulk_create/bulk_update وSQL الخام. الاستثناءات الأخرى: مسارات الواجهة المعفاة في الـ Middleware.
_WRITE_SQL = re.compile(r'^\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+"?(\w+)"?', re.IGNORECASE)

WRITE_ALLOWED_TABLES = frozenset({
    "django_session", "accounts_user", "accounts_passwordresetotp", "accounts_passwordadminevent",
    "subscriptions_subscriptionpayment", "subscriptions_subscriptionevent",
    "medical_records_auditlog", "mcms_cache",  # جدول الكاش (CACHES LOCATION): كتابته ليست بيانات مستشفى
    "unified_record_accesslog", "unified_record_consentlog", "unified_record_breakglasslog", "unified_record_changelog",
})


def write_blocker(execute, sql, params, many, context):
    """execute_wrapper لقاعدة البيانات: يرفض الكتابة على الجداول غير المسموح بها (يُركَّب فقط في طلب/عملية «قراءة فقط»)."""
    match = _WRITE_SQL.match(sql)
    if match and match.group(1).lower() not in WRITE_ALLOWED_TABLES:
        raise HospitalReadOnly("اشتراك المستشفى منتهٍ: النظام بوضع القراءة فقط.")
    return execute(sql, params, many, context)


@contextmanager
def read_only_scope():
    """سياق للطلبات/الأوامر/المهام الخلفية لمستشفى «قراءة فقط»، بطبقتين:
    (1) execute_wrapper في بايثون (رسالة واضحة، يعمل على أي قاعدة)،
    (2) PostgreSQL: إعداد `mcms.read_only=on` محلي للمعاملة تفحصه triggers على كل جدول (core.db_guards): يمنع أي كتابة
        حتى SQL الخام وCTE وCOPY وbulk_*، ولا يعتمد على Regex. الإعداد يُمسح عند نهاية المعاملة."""
    from django.db import DatabaseError, connection, transaction

    with ExitStack() as stack:
        stack.enter_context(connection.execute_wrapper(write_blocker))
        if connection.vendor == "postgresql":
            stack.enter_context(transaction.atomic())
            with connection.cursor() as cur:
                cur.execute("SELECT set_config('mcms.read_only', 'on', true)")
            try:
                yield
            finally:
                try:
                    with connection.cursor() as cur:
                        cur.execute("SELECT set_config('mcms.read_only', '', true)")
                except DatabaseError:
                    pass  # معاملة فاشلة: التراجع نفسه يمسح الإعداد المحلي
        else:
            yield


def set_read_only_hospitals(ids):
    _local.ids = frozenset(ids or ())


def read_only_hospital_ids():
    return getattr(_local, "ids", frozenset())


def hospital_is_read_only(hospital_id):
    """فحص مباشر (للأوامر والمهام الخلفية): مستشفى بلا اشتراك = قراءة فقط (Fail Closed)."""
    from .models import Subscription

    sub = Subscription.objects.filter(hospital_id=hospital_id).first()
    return sub is None or sub.is_read_only()


def _hospital_of(instance):
    branch_id = getattr(instance, "branch_id", None)
    if branch_id is None:
        invoice = getattr(instance, "invoice", None) if getattr(instance, "invoice_id", None) else None
        branch_id = getattr(invoice, "branch_id", None)
    if branch_id is None:
        return None
    from core.models import Branch

    return Branch.objects.filter(pk=branch_id).values_list("hospital_id", flat=True).first()


def block_write(sender, instance, **kwargs):
    blocked = read_only_hospital_ids()
    if not blocked:
        return
    if _hospital_of(instance) in blocked:
        raise HospitalReadOnly("اشتراك المستشفى منتهٍ: النظام بوضع القراءة فقط.")
