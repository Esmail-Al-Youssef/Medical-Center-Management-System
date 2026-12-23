"""اختبارات حرّاس PostgreSQL للملكية (تُتخطّى خارج PostgreSQL؛ نتيجتها «غير مُشغَّلة» وليست نجاحاً).

تتجاوز طبقة Django عمداً (SQL خام) لإثبات أن الحماية لا تعتمد على Signals.
"""
import unittest

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, transaction
from django.test import TransactionTestCase, tag

from core.test_utils import make_hospital
from tenancy.models import HospitalMembership, MembershipRole

User = get_user_model()


@tag("strict")
@unittest.skipUnless(connection.vendor == "postgresql", "يتطلب PostgreSQL")
class UserBranchGuardTests(TransactionTestCase):
    def setUp(self):
        from core import db_guards
        db_guards.install()
        self.ha, self.ba = make_hospital()
        self.hb, self.bb = make_hospital()
        self.user = User.objects.create_user(username="guard_u", password="Aa123456!x", role="RECEPTIONIST")

    def _raw_assign(self, user_id, branch_id):
        with connection.cursor() as cur:
            cur.execute("INSERT INTO accounts_user_branches (user_id, branch_id) VALUES (%s, %s)", [user_id, branch_id])

    def test_user_without_membership_cannot_get_branch_raw_sql(self):
        with self.assertRaises(DatabaseError), transaction.atomic():
            self._raw_assign(self.user.pk, self.ba.pk)

    def test_cross_hospital_assignment_rejected_raw_sql(self):
        HospitalMembership.objects.create(user=self.user, hospital=self.ha, role=MembershipRole.STAFF)
        with self.assertRaises(DatabaseError), transaction.atomic():
            self._raw_assign(self.user.pk, self.bb.pk)
        self._raw_assign(self.user.pk, self.ba.pk)  # نفس المستشفى مقبول

    def test_membership_delete_blocked_while_branches_assigned(self):
        m = HospitalMembership.objects.create(user=self.user, hospital=self.ha, role=MembershipRole.STAFF)
        self._raw_assign(self.user.pk, self.ba.pk)
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("DELETE FROM tenancy_hospitalmembership WHERE id = %s", [m.pk])

    def test_membership_hospital_change_blocked_while_branches_assigned(self):
        m = HospitalMembership.objects.create(user=self.user, hospital=self.ha, role=MembershipRole.STAFF)
        self._raw_assign(self.user.pk, self.ba.pk)
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("UPDATE tenancy_hospitalmembership SET hospital_id = %s WHERE id = %s", [self.hb.pk, m.pk])

    def test_branch_with_users_cannot_move_hospital(self):
        HospitalMembership.objects.create(user=self.user, hospital=self.ha, role=MembershipRole.STAFF)
        self._raw_assign(self.user.pk, self.ba.pk)
        with self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("UPDATE core_branch SET hospital_id = %s WHERE id = %s", [self.hb.pk, self.ba.pk])
