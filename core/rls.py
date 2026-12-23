"""طبقة PostgreSQL Row-Level Security (اختيارية: MCMS_RLS_ENABLED، الافتراضي False).

**حالة التحقق: مكتوبة في الكود؛ غير مُتحقَّق منها على PostgreSQL حقيقي.** لا تُعدّ فعّالة قبل نجاح
`python manage.py rls_status` + اختبارات core/test_rls.py على قاعدة PostgreSQL بدور تطبيق مناسب.

التصميم:
- السياق: `app.hospital_id` يُضبط بـ set_config(..., is_local=true) أي `SET LOCAL` داخل معاملة؛ ينتهي بنهايتها
  فلا يتسرّب عبر اتصالات معاد استخدامها أو pgbouncer بوضع transaction. بلا سياق ⇒ لا صفوف (Fail Closed).
- الجداول ذات `hospital_id` المباشر: USING/WITH CHECK مقارنة مباشرة.
- الجداول ذات `branch_id`: الفرع ضمن فروع مستشفى السياق. (صفوف بفرع NULL غير مرئية.)
- جداول الهوية/الإقلاع (users, membership, hospital, branch, الاشتراكات، المنصة) لا تُغطّى بـ RLS لأن تحديد السياق نفسه
  يقرؤها؛ تحميها حرّاس db_guards وطبقة التطبيق. الجداول الفرعية التي تملك FK لمريض/طلب فقط (بلا hospital/branch)
  تُدرج «غير مغطاة» في التقرير (`rls_status`) ولا يُدّعى تغطيتها.
- الأدوار: التركيب يعمل بدور المالك/الهجرات؛ التطبيق يتصل بدور آخر (ليس مالكاً ولا superuser ولا BYPASSRLS).
"""
import contextlib
import logging

from django.apps import apps
from django.conf import settings
from django.db import connection, connections, transaction

logger = logging.getLogger("mcms.security")

GUC = "app.hospital_id"
CTX = f"NULLIF(current_setting('{GUC}', true), '')::bigint"
POLICY = "mcms_rls"

# جداول لا تُغطّى عمداً (هوية/إقلاع/منصة) — انظر وصف الوحدة.
EXCLUDED_PREFIXES = ("auth_", "django_", "contenttypes_", "subscriptions_", "platform_console_", "tenancy_", "accounts_", "sessions_")
EXCLUDED_TABLES = {"core_hospital", "core_branch"}


def enabled():
    return bool(getattr(settings, "MCMS_RLS_ENABLED", False))


def classify():
    """يعيد (hospital_tables, branch_tables, uncovered)."""
    hospital_tables, branch_tables, uncovered = [], [], []
    for model in apps.get_models():
        meta = model._meta
        if meta.proxy or meta.abstract or not meta.managed:
            continue
        table = meta.db_table
        if table in EXCLUDED_TABLES or table.startswith(EXCLUDED_PREFIXES):
            continue
        names = {f.attname for f in meta.concrete_fields}
        if "hospital_id" in names:
            hospital_tables.append(table)
        elif "branch_id" in names:
            branch_tables.append(table)
        else:
            uncovered.append(table)
    return sorted(set(hospital_tables)), sorted(set(branch_tables)), sorted(set(uncovered))


def _condition(kind):
    if kind == "hospital":
        return f"hospital_id = {CTX}"
    return f"branch_id IN (SELECT id FROM core_branch WHERE hospital_id = {CTX})"


def install(using="default", app_role=None):
    """يفعّل ENABLE+FORCE RLS ويُنشئ السياسات. يُشغَّل بدور المالك. لا ينشئ أدواراً ولا كلمات مرور."""
    conn = connections[using]
    if conn.vendor != "postgresql":
        return {"installed": 0, "reason": "not-postgresql"}
    qn = conn.ops.quote_name
    existing = set(conn.introspection.table_names())
    hosp, branch, uncovered = classify()
    count = 0
    with conn.cursor() as cur:
        for kind, tables in (("hospital", hosp), ("branch", branch)):
            for table in tables:
                if table not in existing:
                    continue
                cond = _condition(kind)
                cur.execute(f"ALTER TABLE {qn(table)} ENABLE ROW LEVEL SECURITY")
                cur.execute(f"ALTER TABLE {qn(table)} FORCE ROW LEVEL SECURITY")
                cur.execute(f"DROP POLICY IF EXISTS {POLICY} ON {qn(table)}")
                cur.execute(f"CREATE POLICY {POLICY} ON {qn(table)} FOR ALL USING ({cond}) WITH CHECK ({cond})")
                count += 1
        if app_role:
            role = qn(app_role)
            cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = %s", [app_role])
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"الدور {app_role} غير موجود (أنشئه يدوياً بلا CREATEDB/SUPERUSER/BYPASSRLS).")
            if row[0] or row[1]:
                raise ValueError(f"الدور {app_role} superuser أو BYPASSRLS: يتجاوز RLS. مرفوض.")
            cur.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
            cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}")
            cur.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
    logger.warning("rls_installed tables=%s uncovered=%s", count, len(uncovered))
    return {"installed": count, "uncovered": uncovered}


def uninstall(using="default"):
    """يزيل السياسات ويعطّل RLS على الجداول المغطاة (للاختبارات والتراجع الإداري). لا يمسّ البيانات."""
    conn = connections[using]
    if conn.vendor != "postgresql":
        return 0
    qn = conn.ops.quote_name
    existing = set(conn.introspection.table_names())
    hosp, branch, _unc = classify()
    count = 0
    with conn.cursor() as cur:
        for table in hosp + branch:
            if table not in existing:
                continue
            cur.execute(f"DROP POLICY IF EXISTS {POLICY} ON {qn(table)}")
            cur.execute(f"ALTER TABLE {qn(table)} NO FORCE ROW LEVEL SECURITY")
            cur.execute(f"ALTER TABLE {qn(table)} DISABLE ROW LEVEL SECURITY")
            count += 1
    return count


def status(using="default"):
    """تقرير حقيقي من القاعدة: دور الاتصال وحالة كل جدول. لا يدّعي فعالية إن كان الدور يتجاوز RLS."""
    conn = connections[using]
    if conn.vendor != "postgresql":
        return {"vendor": conn.vendor, "effective": False, "reason": "غير PostgreSQL"}
    hosp, branch, uncovered = classify()
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, r.rolsuper, r.rolbypassrls FROM pg_roles r WHERE r.rolname = current_user")
        user, sup, byp = cur.fetchone()
        cur.execute(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, pg_get_userbyid(c.relowner) "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'"
        )
        info = {r[0]: r[1:] for r in cur.fetchall()}
    missing, owned = [], []
    for table in hosp + branch:
        rs, rf, owner = info.get(table, (False, False, None))
        if not (rs and rf):
            missing.append(table)
        if owner == user:
            owned.append(table)
    effective = not sup and not byp and not owned and not missing
    return {
        "vendor": "postgresql", "role": user, "superuser": sup, "bypassrls": byp,
        "tables_covered": len(hosp) + len(branch), "tables_without_rls": missing,
        "tables_owned_by_current_role": owned, "uncovered_models": uncovered, "effective": effective,
    }


def set_context(hospital_id):
    """يضبط سياق المستشفى للمعاملة الحالية فقط (SET LOCAL). يتطلب معاملة مفتوحة."""
    if connection.vendor != "postgresql":
        return
    if not connection.in_atomic_block:
        raise RuntimeError("RLS context requires an open transaction (SET LOCAL).")
    with connection.cursor() as cur:
        cur.execute("SELECT set_config(%s, %s, true)", [GUC, "" if hospital_id is None else str(int(hospital_id))])


@contextlib.contextmanager
def rls_context(hospital_id):
    """للأوامر الإدارية والمهام الخلفية: معاملة + سياق مستشفى واحد؛ يُمسح عند الخروج."""
    if connection.vendor != "postgresql" or not enabled():
        yield
        return
    with transaction.atomic():
        set_context(hospital_id)
        yield
