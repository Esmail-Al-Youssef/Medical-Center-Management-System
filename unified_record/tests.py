import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserRole
from core.models import Branch, Hospital
from patients.models import Patient
from tenancy.models import HospitalMembership
from unified_record import services
from unified_record.models import AccessLog, ChangeLog, ClinicalEntry, ConsentLog, EntryStatus, IdentityLinkEvent

User = get_user_model()


def staff(username, hospital, branch, role=UserRole.DOCTOR):
    user = User(username=username, role=role, is_active=True)
    user.set_password("Aa123456!x")
    user.save()
    HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": hospital, "role": "STAFF"})
    user.branches.add(branch)
    return user


def patient(name, branch, national_id=None):
    return Patient.objects.create(
        full_name=name, birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0999000000", branch=branch, national_id=national_id,
    )


class Base(TestCase):
    def setUp(self):
        self.h1 = Hospital.objects.get(name="مركز طبي")
        self.b1 = Branch.objects.filter(hospital=self.h1, is_main=True).first()
        self.h2 = Hospital.objects.create(name="مستشفى الشمال")
        self.b2 = Branch.objects.create(name="الشمال الرئيسي", hospital=self.h2, is_main=True)
        self.doc1 = staff("ur_doc1", self.h1, self.b1)
        self.doc2 = staff("ur_doc2", self.h2, self.b2)
        self.rec2 = staff("ur_rec2", self.h2, self.b2, UserRole.RECEPTIONIST)
        self.rec1 = staff("ur_rec1", self.h1, self.b1, UserRole.RECEPTIONIST)
        self.p1 = patient("أحمد علي", self.b1, "11111111111")
        self.p2 = patient("أحمد علي", self.b2, "11111111111")  # نفس الشخص في مستشفى آخر

    def link(self):
        services.link_identity(self.p2, self.p1.identity, self.rec2, verified=True)
        self.p2.refresh_from_db()

    def consent(self, scopes=("ALLERGIES",), days=30):
        today = datetime.date.today()
        return services.grant_consent(
            patient=self.p1, to_hospital=self.h2, scopes=list(scopes), purpose="CONTINUITY", method="WRITTEN",
            valid_from=today, valid_to=today + datetime.timedelta(days=days), actor=self.rec1,
        )


class IdentityTests(Base):
    def test_same_national_id_allowed_in_two_hospitals(self):
        self.assertNotEqual(self.p1.pk, self.p2.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            patient("مكرر", self.b1, "11111111111")

    def test_no_automatic_merge_by_similarity(self):
        self.assertNotEqual(self.p1.identity_id, self.p2.identity_id)

    def test_link_requires_verification_and_own_hospital(self):
        with self.assertRaises(ValidationError):
            services.link_identity(self.p2, self.p1.identity, self.rec2, verified=False)
        with self.assertRaises(PermissionDenied):
            services.link_identity(self.p2, self.p1.identity, self.rec1, verified=True)
        self.link()
        self.assertEqual(self.p2.identity_id, self.p1.identity_id)

    def test_hospital_is_stamped_from_branch(self):
        self.assertEqual(self.p1.hospital, self.h1)
        self.assertEqual(self.p2.hospital, self.h2)


class SharingTests(Base):
    def setUp(self):
        super().setUp()
        self.link()
        self.allergy = services.add_entry(patient=self.p1, kind="ALLERGY", text="بنسلين", severity="شديدة", actor=self.doc1)
        self.chronic = services.add_entry(patient=self.p1, kind="CHRONIC", text="سكري", severity="", actor=self.doc1)

    def ids(self, user):
        entries, via = services.visible_entries(patient=self.p2, user=user)
        return {e.pk for e in entries}, via

    def test_without_consent_nothing_is_shared(self):
        ids, via = self.ids(self.doc2)
        self.assertEqual(ids, set())
        self.assertEqual(via, "OWN")

    def test_consent_shares_only_its_scope(self):
        self.consent(("ALLERGIES",))
        ids, via = self.ids(self.doc2)
        self.assertEqual(ids, {self.allergy.pk})
        self.assertEqual(via, "CONSENT")

    def test_withdrawn_consent_stops_sharing(self):
        consent = self.consent()
        services.withdraw_consent(consent, self.rec1)
        self.assertEqual(self.ids(self.doc2)[0], set())

    def test_expired_consent_does_not_share(self):
        consent = self.consent()
        consent.valid_from = datetime.date.today() - datetime.timedelta(days=10)
        consent.valid_to = datetime.date.today() - datetime.timedelta(days=1)
        consent.save()
        self.assertEqual(self.ids(self.doc2)[0], set())

    def test_consent_is_for_the_named_hospital_only(self):
        h3 = Hospital.objects.create(name="مستشفى ثالث")
        b3 = Branch.objects.create(name="ثالث", hospital=h3, is_main=True)
        doc3 = staff("ur_doc3", h3, b3)
        p3 = patient("أحمد علي", b3, "11111111111")
        services.link_identity(p3, self.p1.identity, staff("ur_rec3", h3, b3, UserRole.RECEPTIONIST), verified=True)
        p3.refresh_from_db()
        self.consent()
        entries, via = services.visible_entries(patient=p3, user=doc3)
        self.assertEqual(entries.count(), 0)

    def test_break_glass_opens_all_for_short_time_and_is_logged(self):
        with self.assertRaises(ValidationError):
            services.open_break_glass(patient=self.p2, reason="قصير", actor=self.doc2)
        event = services.open_break_glass(patient=self.p2, reason="مريض فاقد الوعي في الإسعاف", actor=self.doc2)
        ids, via = self.ids(self.doc2)
        self.assertEqual(via, "BREAK_GLASS")
        self.assertEqual(ids, {self.allergy.pk, self.chronic.pk})
        event.expires_at = timezone.now() - datetime.timedelta(minutes=1)
        event.save()
        self.assertEqual(self.ids(self.doc2)[0], set())

    def test_every_read_is_logged(self):
        before = AccessLog.objects.count()
        self.ids(self.doc2)
        self.assertEqual(AccessLog.objects.count(), before + 1)

    def test_user_of_another_hospital_cannot_read_the_file(self):
        with self.assertRaises(PermissionDenied):
            services.visible_entries(patient=self.p1, user=self.doc2)

    def test_foreign_entries_keep_provenance(self):
        self.consent()
        entries, _via = services.visible_entries(patient=self.p2, user=self.doc2)
        self.assertEqual(entries.get().source_hospital, self.h1)


class CorrectionTests(Base):
    def test_correction_preserves_old_and_links(self):
        entry = services.add_entry(patient=self.p1, kind="ALLERGY", text="بنسلين", severity="", actor=self.doc1)
        new = services.correct_entry(entry, text="أموكسيسيلين", severity="", reason="خطأ إملائي", actor=self.doc1)
        entry.refresh_from_db()
        self.assertEqual(entry.status, EntryStatus.SUPERSEDED)
        self.assertEqual(new.supersedes, entry)
        self.assertEqual(ClinicalEntry.objects.count(), 2)

    def test_other_hospital_cannot_edit(self):
        entry = services.add_entry(patient=self.p1, kind="ALLERGY", text="بنسلين", severity="", actor=self.doc1)
        with self.assertRaises(PermissionDenied):
            services.correct_entry(entry, text="x", severity="", reason="r", actor=self.doc2)
        with self.assertRaises(PermissionDenied):
            services.add_entry(patient=self.p1, kind="ALLERGY", text="x", severity="", actor=self.doc2)

    def test_only_doctors_write(self):
        with self.assertRaises(PermissionDenied):
            services.add_entry(patient=self.p1, kind="ALLERGY", text="x", severity="", actor=self.rec1)


class LogsTests(Base):
    def test_logs_are_append_only(self):
        self.consent()
        log = ConsentLog.objects.first()
        with self.assertRaises(ValidationError):
            log.save()
        with self.assertRaises(ValidationError):
            log.delete()
        with self.assertRaises(ValidationError):
            ConsentLog.objects.all().update(details="x")
        with self.assertRaises(ValidationError):
            ConsentLog.objects.all().delete()

    def test_change_log_written(self):
        services.add_entry(patient=self.p1, kind="ALLERGY", text="x", severity="", actor=self.doc1)
        self.assertEqual(ChangeLog.objects.filter(action="CREATED").count(), 1)


class ConsentRuleTests(Base):
    def test_rules(self):
        today = datetime.date.today()
        kw = dict(patient=self.p1, purpose="CONTINUITY", method="WRITTEN", valid_from=today, actor=self.rec1)
        with self.assertRaises(ValidationError):
            services.grant_consent(to_hospital=self.h2, scopes=[], valid_to=today, **kw)
        with self.assertRaises(ValidationError):
            services.grant_consent(to_hospital=self.h1, scopes=["ALLERGIES"], valid_to=today, **kw)
        with self.assertRaises(ValidationError):
            services.grant_consent(to_hospital=self.h2, scopes=["ALLERGIES"], valid_to=today + datetime.timedelta(days=999), **kw)
        kw["method"] = "GUARDIAN"
        with self.assertRaises(ValidationError):
            services.grant_consent(to_hospital=self.h2, scopes=["ALLERGIES"], valid_to=today, **kw)

    def test_other_hospital_cannot_grant_for_my_patient(self):
        today = datetime.date.today()
        with self.assertRaises(PermissionDenied):
            services.grant_consent(
                patient=self.p1, to_hospital=self.h2, scopes=["ALLERGIES"], purpose="CONTINUITY", method="WRITTEN",
                valid_from=today, valid_to=today, actor=self.rec2,
            )


class RecordViewTests(Base):
    def test_page_renders_for_own_doctor(self):
        self.client.force_login(self.doc1)
        self.assertEqual(self.client.get(reverse("unified_record:record", args=[self.p1.pk])).status_code, 200)

    def test_other_hospital_gets_404(self):
        self.client.force_login(self.doc2)
        self.assertEqual(self.client.get(reverse("unified_record:record", args=[self.p1.pk])).status_code, 404)

    def test_owner_without_hospital_context_has_no_medical_access(self):
        owner = User(username="ur_owner", role=UserRole.ADMIN, is_superuser=True, is_staff=True, is_active=True)
        owner.set_password("Aa123456!x")
        owner.save()
        self.client.force_login(owner)
        self.assertIn(self.client.get(reverse("unified_record:record", args=[self.p1.pk])).status_code, (302, 403, 404))

    def test_add_entry_via_view(self):
        self.client.force_login(self.doc1)
        response = self.client.post(reverse("unified_record:entry_add", args=[self.p1.pk]), {"kind": "ALLERGY", "text": "لاتكس", "severity": ""})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ClinicalEntry.objects.filter(text="لاتكس").exists())


from django.test import override_settings as _override  # noqa: E402


class SharingDisabledByDefaultTests(TestCase):
    """السياسة الطبية غير معتمدة: بدون تفعيل صريح لا موافقة عابرة للمستشفيات ولا طوارئ."""

    @_override(MCMS_UNIFIED_RECORD_SHARING_ENABLED=False)
    def test_grant_and_break_glass_refused_when_disabled(self):
        from django.core.exceptions import ValidationError

        from unified_record import services

        with self.assertRaises(ValidationError):
            services.grant_consent(patient=None, to_hospital=None, scopes=[], purpose="", method="", valid_from=None, valid_to=None, actor=None)
        with self.assertRaises(ValidationError):
            services.open_break_glass(patient=None, reason="", actor=None)


class IdentityLinkUiServiceTests(Base):
    def test_link_by_number_requires_exact_match_basis_and_consent_note_and_is_logged(self):
        number = self.p1.identity.identity_number
        with self.assertRaises(ValidationError):  # رقم خاطئ: رسالة موحّدة
            services.link_by_identity_number(patient=self.p2, identity_number="UID-99999999", basis="NATIONAL_ID", consent_method="WRITTEN_FORM", consent_ref="F-1", actor_confirmed=True, actor=self.rec2)
        with self.assertRaises(ValidationError):  # بلا أساس تحقق
            services.link_by_identity_number(patient=self.p2, identity_number=number, basis="", consent_method="WRITTEN_FORM", consent_ref="F-1", actor_confirmed=True, actor=self.rec2)
        with self.assertRaises(ValidationError):  # بلا توثيق موافقة
            services.link_by_identity_number(patient=self.p2, identity_number=number, basis="NATIONAL_ID", consent_method="", consent_ref=" ", actor_confirmed=False, actor=self.rec2)
        self.p2.birth_date = datetime.date(1991, 1, 1)
        self.p2.save()
        with self.assertRaises(ValidationError):  # بيانات غير مطابقة تماماً: لا ربط بالتشابه
            services.link_by_identity_number(patient=self.p2, identity_number=number, basis="NATIONAL_ID", consent_method="WRITTEN_FORM", consent_ref="F-1", actor_confirmed=True, actor=self.rec2)
        self.p2.birth_date = datetime.date(1990, 1, 1)
        self.p2.save()
        services.link_by_identity_number(patient=self.p2, identity_number=number, basis="NATIONAL_ID", consent_method="WRITTEN_FORM", consent_ref="F-2", actor_confirmed=True, actor=self.rec2)
        self.p2.refresh_from_db()
        self.assertEqual(self.p2.identity_id, self.p1.identity_id)
        ev = IdentityLinkEvent.objects.get(action="LINK")
        self.assertEqual((ev.hospital, ev.source_hospital, ev.actor), (self.h2, self.h1, self.rec2))

    def test_other_hospital_staff_cannot_link_or_unlink(self):
        with self.assertRaises(PermissionDenied):
            services.link_by_identity_number(patient=self.p2, identity_number=self.p1.identity.identity_number, basis="PASSPORT", consent_method="WRITTEN_FORM", consent_ref="x", actor_confirmed=True, actor=self.rec1)

    def test_unlink_keeps_every_medical_record_and_withdraws_outgoing_consents(self):
        self.link()
        entry = services.add_entry(patient=self.p2, kind="ALLERGY", text="بنسلين", severity="", actor=self.doc2)
        services.unlink_identity(patient=self.p2, actor=self.rec2, reason="ربط خاطئ")
        self.p2.refresh_from_db()
        self.assertNotEqual(self.p2.identity_id, self.p1.identity_id)
        entry.refresh_from_db()
        self.assertEqual(entry.identity_id, self.p2.identity_id)  # لم يُحذف، وانتقل مع ملف مستشفاه
        self.assertTrue(ClinicalEntry.objects.filter(pk=entry.pk).exists())
        self.assertEqual(IdentityLinkEvent.objects.filter(action="UNLINK").count(), 1)
        with self.assertRaises(ValidationError):  # لم يعد مرتبطاً
            services.unlink_identity(patient=self.p2, actor=self.rec2, reason="مرة ثانية")

    def test_link_log_is_append_only(self):
        self.link()
        ev = IdentityLinkEvent.objects.first()
        with self.assertRaises(ValidationError):
            ev.delete()
