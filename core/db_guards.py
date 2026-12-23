"""ضوابط على مستوى PostgreSQL (طبقة أخيرة لا تعتمد على كود التطبيق ولا على Regex):

1) **Read-Only:** trigger على كل جدول يرفض INSERT/UPDATE/DELETE/TRUNCATE عندما يكون إعداد الجلسة/المعاملة
   `mcms.read_only = 'on'` (يضبطه `subscriptions.guard.read_only_scope()` أثناء طلب/عملية مستشفى منتهٍ).
   يشمل SQL الخام وCTE وCOPY FROM وbulk_*. الجداول المسموح بها صراحةً مستثناة (انظر WRITE_ALLOWED_TABLES).
2) **اتساق الملكية:** مريض ← فرعه يتبع مستشفى المريض؛ `known_branches` لا يعبر مستشفى؛ تعيين موظف على فرع من مستشفى عضويته فقط.
   تعمل حتى مع bulk_create والـ Admin والـ SQL الخام.

لا يغطي DDL (CREATE/ALTER/DROP): حساب التطبيق لا يجب أن يملك صلاحية DDL في الإنتاج (انظر docs/RLS_AND_DB_ISOLATION.md).
يُثبَّت بعد كل `migrate` (idempotent) ويمكن تشغيله يدوياً: python manage.py install_db_guards
"""
import logging

from django.apps import apps
from django.db import connection

logger = logging.getLogger("mcms.security")

NEVER_GUARD_PREFIXES = ("auth_", "django_", "contenttypes_")
ALWAYS_ALLOWED = {"django_session", "django_migrations", "django_content_type", "django_admin_log"}

FUNCTIONS = r"""
CREATE OR REPLACE FUNCTION mcms_readonly_guard() RETURNS trigger AS $$
BEGIN
  IF current_setting('mcms.read_only', true) = 'on' THEN
    RAISE EXCEPTION 'mcms: hospital is read-only' USING ERRCODE = '25006';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_readonly_guard_stmt() RETURNS trigger AS $$
BEGIN
  IF current_setting('mcms.read_only', true) = 'on' THEN
    RAISE EXCEPTION 'mcms: hospital is read-only' USING ERRCODE = '25006';
  END IF;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_check_patient_branch() RETURNS trigger AS $$
DECLARE bh bigint;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.branch_id IS NOT DISTINCT FROM OLD.branch_id AND NEW.hospital_id IS NOT DISTINCT FROM OLD.hospital_id THEN
    RETURN NEW;  -- لا تغيير في الملكية: لا نمنع تحديث سجلات قديمة غير متسقة (تظهر في preflight)
  END IF;
  IF NEW.branch_id IS NOT NULL THEN
    SELECT hospital_id INTO bh FROM core_branch WHERE id = NEW.branch_id;
    IF NEW.hospital_id IS NULL OR bh IS DISTINCT FROM NEW.hospital_id THEN
      RAISE EXCEPTION 'mcms: patient hospital/branch ownership mismatch' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_check_known_branch() RETURNS trigger AS $$
DECLARE ph bigint; bh bigint;
BEGIN
  SELECT hospital_id INTO ph FROM patients_patient WHERE id = NEW.patient_id;
  SELECT hospital_id INTO bh FROM core_branch WHERE id = NEW.branch_id;
  IF ph IS NULL OR bh IS DISTINCT FROM ph THEN
    RAISE EXCEPTION 'mcms: known branch crosses hospitals' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_check_user_branch() RETURNS trigger AS $$
DECLARE uh bigint; bh bigint;
BEGIN
  SELECT hospital_id INTO uh FROM tenancy_hospitalmembership WHERE user_id = NEW.user_id LIMIT 1;
  IF uh IS NULL THEN
    RAISE EXCEPTION 'mcms: cannot assign a branch to a user without hospital membership' USING ERRCODE = '23514';
  END IF;
  SELECT hospital_id INTO bh FROM core_branch WHERE id = NEW.branch_id;
  IF bh IS DISTINCT FROM uh THEN
    RAISE EXCEPTION 'mcms: user assigned to a branch of another hospital' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_check_membership_change() RETURNS trigger AS $$
BEGIN
  -- حذف العضوية أو تغيير مستشفاها بينما للمستخدم فروع مُسنَدة: مرفوض (يجب فكّ الفروع أولاً صراحةً).
  IF TG_OP = 'DELETE' OR (TG_OP = 'UPDATE' AND NEW.hospital_id IS DISTINCT FROM OLD.hospital_id) THEN
    IF EXISTS (SELECT 1 FROM accounts_user_branches ub JOIN core_branch b ON b.id = ub.branch_id
               WHERE ub.user_id = OLD.user_id AND b.hospital_id = OLD.hospital_id) THEN
      RAISE EXCEPTION 'mcms: membership change/delete while user still has branches of the hospital' USING ERRCODE = '23514';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION mcms_check_branch_hospital_change() RETURNS trigger AS $$
BEGIN
  IF NEW.hospital_id IS DISTINCT FROM OLD.hospital_id THEN
    IF EXISTS (SELECT 1 FROM accounts_user_branches WHERE branch_id = OLD.id)
       OR EXISTS (SELECT 1 FROM patients_patient WHERE branch_id = OLD.id) THEN
      RAISE EXCEPTION 'mcms: cannot move a branch that has users or patients to another hospital' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def _guarded_tables():
    from subscriptions.guard import WRITE_ALLOWED_TABLES

    tables = set()
    for model in apps.get_models(include_auto_created=True):
        meta = model._meta
        if meta.proxy or meta.abstract or not meta.managed:
            continue
        table = meta.db_table
        if table in ALWAYS_ALLOWED or table in WRITE_ALLOWED_TABLES or table.startswith(NEVER_GUARD_PREFIXES):
            continue
        tables.add(table)
    return sorted(tables)


def install(using="default"):
    """يثبّت الدوال والـ triggers (PostgreSQL فقط). آمن للتكرار."""
    conn = connection if using == "default" else __import__("django.db", fromlist=["connections"]).connections[using]
    if conn.vendor != "postgresql":
        return 0
    existing = set(conn.introspection.table_names())
    qn = conn.ops.quote_name
    count = 0
    with conn.cursor() as cur:
        cur.execute(FUNCTIONS)
        for table in _guarded_tables():
            if table not in existing:
                continue
            cur.execute(f"DROP TRIGGER IF EXISTS mcms_ro_row ON {qn(table)}")
            cur.execute(f"DROP TRIGGER IF EXISTS mcms_ro_stmt ON {qn(table)}")
            cur.execute(f"CREATE TRIGGER mcms_ro_row BEFORE INSERT OR UPDATE OR DELETE ON {qn(table)} FOR EACH ROW EXECUTE PROCEDURE mcms_readonly_guard()")
            cur.execute(f"CREATE TRIGGER mcms_ro_stmt BEFORE TRUNCATE ON {qn(table)} FOR EACH STATEMENT EXECUTE PROCEDURE mcms_readonly_guard_stmt()")
            count += 1
        ownership = [
            ("patients_patient", "mcms_own_patient", "BEFORE INSERT OR UPDATE", "mcms_check_patient_branch"),
            ("patients_patient_known_branches", "mcms_own_known", "BEFORE INSERT OR UPDATE", "mcms_check_known_branch"),
            ("accounts_user_branches", "mcms_own_userbranch", "BEFORE INSERT OR UPDATE", "mcms_check_user_branch"),
            ("tenancy_hospitalmembership", "mcms_own_membership", "BEFORE UPDATE OR DELETE", "mcms_check_membership_change"),
            ("core_branch", "mcms_own_branchmove", "BEFORE UPDATE", "mcms_check_branch_hospital_change"),
        ]
        for table, name, when, fn in ownership:
            if table in existing:
                cur.execute(f"DROP TRIGGER IF EXISTS {name} ON {qn(table)}")
                cur.execute(f"CREATE TRIGGER {name} {when} ON {qn(table)} FOR EACH ROW EXECUTE PROCEDURE {fn}()")
    logger.info("db_guards_installed tables=%s", count)
    return count


def post_migrate_install(sender=None, using="default", **kwargs):
    if sender is not None and getattr(sender, "label", "") != "core":
        return
    install(using)
