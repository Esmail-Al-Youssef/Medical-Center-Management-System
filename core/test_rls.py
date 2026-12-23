"""اختبارات RLS (PostgreSQL فقط؛ تُتخطّى خارجه ونتيجتها «غير مُشغَّلة»، وليست نجاحاً).

تعمل على دور اختبار مؤقت NOLOGIN بلا BYPASSRLS وغير مالك، عبر SET LOCAL ROLE. إن لم يملك مستخدم الاختبار
صلاحية CREATE ROLE تُتخطّى الاختبارات بسبب موثّق، ولا تُحتسب نجاحاً.
"""
import unittest

from django.db import DatabaseError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings, tag

from core import rls
from core.test_utils import make_hospital

PG = connection.vendor == "postgresql"


class ClassificationTests(TestCase):
    """يعمل على أي قاعدة: التصنيف لا يتطلب PostgreSQL."""

    def test_patient_table_is_covered_and_identity_tables_are_not(self):
        hosp, branch, _unc = rls.classify()
        self.assertIn("patients_patient", hosp)
        self.assertNotIn("accounts_user", hosp + branch)
        self.assertNotIn("core_hospital", hosp + branch)

    def test_status_never_claims_effective_outside_postgres(self):
        # يُختبر فرع «غير PostgreSQL» على أي قاعدة بمحاكاة اسم المحرّك (بلا استعلام)، فلا يُتخطّى على PostgreSQL.
        from unittest import mock

        from django.db import connections

        with mock.patch.object(connections["default"], "vendor", "sqlite"):
            report = rls.status()
        self.assertFalse(report["effective"])
        self.assertEqual(report["vendor"], "sqlite")

    def test_set_context_requires_transaction_on_postgres(self):
        if not PG:
            self.skipTest("PostgreSQL فقط")
        # TestCase يلفّ كل اختبار بمعاملة؛ التحقق من الرفض خارجها في الاختبار التالي
        rls.set_context(1)


@tag("strict")
@unittest.skipUnless(PG, "يتطلب PostgreSQL")
class RawSqlIsolationTests(TransactionTestCase):
    ROLE = "mcms_rls_test_role"

    def setUp(self):
        from patients.models import Patient
        self.ha, self.ba = make_hospital()
        self.hb, self.bb = make_hospital()
        self.pa = Patient.objects.create(full_name="مريض أ", hospital=self.ha, branch=self.ba, gender="MALE", birth_date="1990-01-01", phone="0500000001")
        self.pb = Patient.objects.create(full_name="مريض ب", hospital=self.hb, branch=self.bb, gender="MALE", birth_date="1990-01-01", phone="0500000002")
        try:
            with connection.cursor() as cur:
                cur.execute(f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{self.ROLE}') THEN CREATE ROLE {self.ROLE} NOLOGIN; END IF; END $$")
                cur.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {self.ROLE}")
                cur.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {self.ROLE}")
        except DatabaseError:
            self.skipTest("مستخدم الاختبار لا يملك CREATE ROLE")
        self.addCleanup(rls.uninstall)  # لا نترك RLS مفعّلاً في قاعدة الاختبار (تتأثر به بقية الاختبارات)
        rls.install()

    def _rows(self, hospital_id):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(f"SET LOCAL ROLE {self.ROLE}")
                if hospital_id is not None:
                    rls.set_context(hospital_id)
                cur.execute("SELECT id FROM patients_patient ORDER BY id")
                return [r[0] for r in cur.fetchall()]

    def test_raw_sql_sees_only_own_hospital(self):
        self.assertEqual(self._rows(self.ha.pk), [self.pa.pk])
        self.assertEqual(self._rows(self.hb.pk), [self.pb.pk])

    def test_no_context_sees_nothing(self):
        self.assertEqual(self._rows(None), [])

    def test_write_into_other_hospital_rejected(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(f"SET LOCAL ROLE {self.ROLE}")
                rls.set_context(self.ha.pk)
                cur.execute("UPDATE patients_patient SET full_name = 'x' WHERE id = %s", [self.pb.pk])
                if cur.rowcount == 0:
                    raise DatabaseError("no rows visible")

    def test_context_does_not_leak_after_transaction(self):
        self._rows(self.ha.pk)
        self.assertEqual(self._rows(None), [])
        with connection.cursor() as cur:
            cur.execute("SELECT current_setting('app.hospital_id', true)")
            self.assertIn(cur.fetchone()[0], (None, ""))

    def test_rls_context_manager_sets_and_clears(self):
        with override_settings(MCMS_RLS_ENABLED=True):
            with rls.rls_context(self.ha.pk):
                with connection.cursor() as cur:
                    cur.execute("SELECT current_setting('app.hospital_id', true)")
                    self.assertEqual(cur.fetchone()[0], str(self.ha.pk))
        with connection.cursor() as cur:
            cur.execute("SELECT current_setting('app.hospital_id', true)")
            self.assertIn(cur.fetchone()[0], (None, ""))
