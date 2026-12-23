"""يعبّئ النظام ببيانات تجريبية واقعية للعرض على العميل: python manage.py seed_demo [--password ...] [--force]

آمن التكرار (لا يضاعف البيانات). يرفض العمل عند DEBUG=False إلا مع --force كي لا يلوّث نظاماً حقيقياً.
المرضى التجريبيون موسومون بالعنوان "[DEMO]".
"""
from core.branches import main_branch
import datetime
import random
import secrets
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User, UserRole
from appointments.models import Appointment, AppointmentStatus
from billing.models import Invoice, InvoiceItem, Payment, PaymentMethod
from departments.models import Clinic, Doctor, Specialty, WorkSchedule
from laboratory.models import LabTest
from patients.models import Patient

FIRST = ["أحمد", "محمد", "ياسر", "خالد", "عمر", "سامر", "بشار", "رامي", "فادي", "وسيم", "لينا", "ريم", "هبة", "سلمى", "نور", "دانا", "رشا", "مها", "ياسمين", "لمى"]
LAST = ["الحلبي", "الشامي", "الدمشقي", "العلي", "الخطيب", "القاسم", "النجار", "الحموي", "ديب", "سليمان", "حداد", "منصور"]
SPECIALTIES = [("طب عام", "العيادة العامة"), ("أطفال", "عيادة الأطفال"), ("باطنية", "العيادة الباطنية")]
DOCTORS = [("د. هالة", "الأحمد"), ("د. كرم", "الصالح"), ("د. ماجد", "عيسى")]
TESTS = [("CBC", "تعداد دم كامل", "10^9/L", "4.0 - 11.0", 25), ("GLU", "سكر صائم", "mg/dL", "70 - 100", 10), ("CHOL", "كوليسترول", "mg/dL", "< 200", 15), ("TSH", "هرمون الغدة الدرقية", "mIU/L", "0.4 - 4.0", 30)]


class Command(BaseCommand):
    help = "Seed realistic demo data for presentations."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=None, help="كلمة مرور الحسابات التجريبية؛ إن لم تُعطَ تُولَّد عشوائياً وتُطبع مرة واحدة")
        parser.add_argument("--force", action="store_true", help="allow when DEBUG is False")
        parser.add_argument("--hospital-id", type=int, default=None, help="المستشفى الهدف (إلزامي إن وُجد أكثر من مستشفى)")

    def handle(self, *args, **options):
        from core.branches import set_hospital, unscoped
        from core.models import Branch, Hospital

        if not settings.DEBUG and not options["force"]:
            raise CommandError("DEBUG=False: استخدم --force فقط على نسخة عرض، لا على نظام حقيقي.")
        with unscoped():
            if options["hospital_id"]:
                hospital = Hospital.objects.filter(pk=options["hospital_id"]).first()
                if hospital is None:
                    raise CommandError("المستشفى المحدد غير موجود.")
            else:
                hospitals = list(Hospital.objects.all()[:2])
                if len(hospitals) > 1:
                    raise CommandError("يوجد أكثر من مستشفى: حدّد --hospital-id صراحةً (لا تخمين).")
                hospital = hospitals[0] if hospitals else Hospital.objects.create(name="مستشفى تجريبي (DEMO)")
            if not Branch.objects.filter(hospital=hospital, is_main=True).exists():
                Branch.objects.create(hospital=hospital, name="الفرع الرئيسي", is_main=True)
            set_hospital(hospital)
            try:
                self._seed(options)
            finally:
                set_hospital(None)

    @transaction.atomic
    def _seed(self, options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("DEBUG=False: استخدم --force فقط على نسخة عرض، لا على نظام حقيقي.")
        if User.objects.filter(username="demo_reception").exists():
            self.stdout.write("Demo data already present.")
            return
        rnd = random.Random(2026)
        password = options["password"] or secrets.token_urlsafe(12) + "aA1!"
        today = timezone.localdate()

        reception = User.objects.create_user("demo_reception", password=password, role=UserRole.RECEPTIONIST, first_name="سارة", last_name="الاستقبال")
        accountant = User.objects.create_user("demo_accountant", password=password, role=UserRole.ACCOUNTANT, first_name="باسل", last_name="المحاسب")

        specialties, clinics = [], []
        for spec_name, clinic_name in SPECIALTIES:
            specialties.append(Specialty.objects.get_or_create(name=spec_name, branch=main_branch())[0])
            clinics.append(Clinic.objects.get_or_create(name=clinic_name, branch=main_branch(), defaults={"location": "الطابق الأول"})[0])
        doctors = []
        for i, (first, last) in enumerate(DOCTORS):
            user = User.objects.create_user(f"demo_doctor{i + 1}", password=password, role=UserRole.DOCTOR, first_name=first, last_name=last)
            doctor = Doctor.objects.create(user=user, license_number=f"DEMO-{i + 1:03d}")
            doctor.specialties.add(specialties[i])
            doctor.clinics.add(clinics[i])
            for weekday in (0, 1, 2, 3, 4, 5):  # السبت–الخميس
                WorkSchedule.objects.create(doctor=doctor, clinic=clinics[i], weekday=weekday,
                                            start_time=datetime.time(9, 0), end_time=datetime.time(15, 0))
            doctors.append((doctor, specialties[i], clinics[i]))

        for code, name, unit, rng, price in TESTS:
            LabTest.objects.get_or_create(code=code, branch=main_branch(), defaults={"name": name, "unit": unit, "reference_range": rng, "price": price})

        patients = []
        for i in range(28):
            patient = Patient.objects.create(
                full_name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                birth_date=datetime.date(rnd.randint(1950, 2018), rnd.randint(1, 12), rnd.randint(1, 28)),
                gender="MALE" if i % 2 == 0 else "FEMALE",
                phone=f"09{rnd.randint(30000000, 99999999)}", address="[DEMO]", created_by=reception,
            )
            Patient.objects.filter(pk=patient.pk).update(created_at=timezone.now() - datetime.timedelta(days=rnd.randint(0, 59)))
            patients.append(patient)

        portal_user = User.objects.create_user("demo_patient", password=password, role=UserRole.PATIENT, first_name=patients[0].full_name)
        patients[0].user = portal_user
        patients[0].save(update_fields=["user"])

        slot_counter = {}
        completed = []
        for offset in range(-45, 8):
            day = today + datetime.timedelta(days=offset)
            if day.weekday() == 4:  # الجمعة عطلة
                continue
            for doctor, spec, clinic in doctors:
                for _n in range(rnd.randint(2, 5)):
                    key = (doctor.pk, day)
                    index = slot_counter.get(key, 0)
                    slot_counter[key] = index + 1
                    start = (datetime.datetime.combine(day, datetime.time(9, 0)) + datetime.timedelta(minutes=30 * index)).time()
                    end = (datetime.datetime.combine(day, datetime.time(9, 0)) + datetime.timedelta(minutes=30 * index + 30)).time()
                    if offset < 0:
                        status = rnd.choices([AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW], [80, 12, 8])[0]
                    else:
                        status = rnd.choice([AppointmentStatus.SCHEDULED, AppointmentStatus.CONFIRMED])
                    appointment = Appointment.objects.create(
                        patient=rnd.choice(patients), doctor=doctor, clinic=clinic, specialty=spec,
                        date=day, start_time=start, end_time=end, status=status, created_by=reception,
                    )
                    if status == AppointmentStatus.COMPLETED:
                        completed.append(appointment)

        methods = [PaymentMethod.CASH, PaymentMethod.CASH, PaymentMethod.CARD]
        for appointment in completed:
            when = timezone.make_aware(datetime.datetime.combine(appointment.date, datetime.time(12, 0)))
            invoice = Invoice.objects.create(patient=appointment.patient, created_by=accountant)
            InvoiceItem.objects.create(invoice=invoice, description="كشفية", quantity=1, unit_price=Decimal("50.00"))
            if rnd.random() < 0.3:
                InvoiceItem.objects.create(invoice=invoice, description="تحليل مخبري", quantity=1, unit_price=Decimal("25.00"))
            total = invoice.total_amount
            paid_amount = total if rnd.random() < 0.8 else total / 2
            payment = Payment.objects.create(invoice=invoice, amount=paid_amount, method=rnd.choice(methods), recorded_by=accountant)
            Payment.objects.filter(pk=payment.pk).update(paid_at=when)
            Invoice.objects.filter(pk=invoice.pk).update(created_at=when)
            invoice.refresh_from_db()
            invoice.refresh_status()

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. Users: demo_reception, demo_accountant, demo_doctor1..3, demo_patient — password: {password}"
        ))
