import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

ID = ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"))
CREATED = ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء"))
UPDATED = ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل"))
U = settings.AUTH_USER_MODEL


def log_fields(extra):
    return [
        ID,
        ("details", models.CharField(blank=True, max_length=255)),
        ("at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
        ("actor", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
        ("hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.hospital")),
        ("identity", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="patients.patientidentity")),
    ] + extra


LOG_OPTIONS = {"abstract": False, "ordering": ["-at", "-id"]}


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(U),
        ("core", "0012_main_branch_per_hospital"),
        ("patients", "0007_backfill_hospital_identity"),
    ]

    operations = [
        migrations.CreateModel(
            name="MedicalConsent",
            fields=[
                ID, CREATED, UPDATED,
                ("scopes", models.CharField(max_length=120, verbose_name="النطاق (مفصول بفواصل)")),
                ("purpose", models.CharField(choices=[("CONTINUITY", "استمرارية الرعاية"), ("REFERRAL", "تحويل طبي"), ("SECOND_OPINION", "رأي طبي ثانٍ")], max_length=20, verbose_name="الغرض")),
                ("method", models.CharField(choices=[("WRITTEN", "موافقة خطية موقّعة"), ("VERBAL", "موافقة شفهية موثَّقة"), ("GUARDIAN", "موافقة ولي الأمر")], max_length=10, verbose_name="طريقة أخذ الموافقة")),
                ("guardian_name", models.CharField(blank=True, max_length=150, verbose_name="اسم ولي الأمر")),
                ("valid_from", models.DateField(verbose_name="تبدأ في")),
                ("valid_to", models.DateField(verbose_name="تنتهي في")),
                ("withdrawn_at", models.DateTimeField(blank=True, editable=False, null=True, verbose_name="سُحبت في")),
                ("captured_by", models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
                ("from_hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="consents_given", to="core.hospital", verbose_name="المستشفى المصدر")),
                ("identity", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="consents", to="patients.patientidentity", verbose_name="الهوية")),
                ("to_hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="consents_received", to="core.hospital", verbose_name="المستشفى المستلم")),
                ("withdrawn_by", models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
            ],
            options={"verbose_name": "موافقة مشاركة", "verbose_name_plural": "موافقات المشاركة", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="ClinicalEntry",
            fields=[
                ID, CREATED, UPDATED,
                ("kind", models.CharField(choices=[("ALLERGY", "حساسية"), ("CHRONIC", "مرض مزمن"), ("MEDICATION", "دواء حالي")], max_length=12, verbose_name="النوع")),
                ("text", models.CharField(max_length=255, verbose_name="الوصف")),
                ("severity", models.CharField(blank=True, max_length=40, verbose_name="الشدة")),
                ("status", models.CharField(choices=[("ACTIVE", "ساري"), ("SUPERSEDED", "حلّ محله تصحيح"), ("ERROR", "أُدخل بالخطأ")], default="ACTIVE", max_length=12, verbose_name="الحالة")),
                ("correction_reason", models.CharField(blank=True, max_length=255, verbose_name="سبب التصحيح")),
                ("entered_by", models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
                ("identity", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="clinical_entries", to="patients.patientidentity", verbose_name="الهوية")),
                ("source_hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="clinical_entries", to="core.hospital", verbose_name="مستشفى المصدر")),
                ("source_patient", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="clinical_entries", to="patients.patient", verbose_name="ملف المصدر")),
                ("supersedes", models.OneToOneField(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="superseded_by", to="unified_record.clinicalentry")),
            ],
            options={"verbose_name": "مدخل سريري", "verbose_name_plural": "المدخلات السريرية", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="BreakGlassEvent",
            fields=[
                ID, CREATED, UPDATED,
                ("reason", models.CharField(max_length=255, verbose_name="سبب الطوارئ")),
                ("expires_at", models.DateTimeField()),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="break_glass_events", to="core.hospital")),
                ("identity", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="break_glass_events", to="patients.patientidentity")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
                ("user", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=U)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="AccessLog",
            fields=log_fields([
                ("via", models.CharField(max_length=12)),
                ("purpose", models.CharField(blank=True, max_length=20)),
                ("entries_count", models.PositiveIntegerField(default=0)),
            ]),
            options=LOG_OPTIONS,
        ),
        migrations.CreateModel(
            name="ConsentLog",
            fields=log_fields([
                ("action", models.CharField(max_length=12)),
                ("consent", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="unified_record.medicalconsent")),
            ]),
            options=LOG_OPTIONS,
        ),
        migrations.CreateModel(
            name="BreakGlassLog",
            fields=log_fields([
                ("action", models.CharField(max_length=12)),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="unified_record.breakglassevent")),
            ]),
            options=LOG_OPTIONS,
        ),
        migrations.CreateModel(
            name="ChangeLog",
            fields=log_fields([
                ("action", models.CharField(max_length=16)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="unified_record.clinicalentry")),
            ]),
            options=LOG_OPTIONS,
        ),
        migrations.AddConstraint(
            model_name="medicalconsent",
            constraint=models.CheckConstraint(condition=models.Q(("valid_to__gte", models.F("valid_from"))), name="unified_consent_dates_ordered"),
        ),
        migrations.AddConstraint(
            model_name="medicalconsent",
            constraint=models.CheckConstraint(condition=models.Q(("from_hospital", models.F("to_hospital")), _negated=True), name="unified_consent_distinct_hospitals"),
        ),
    ]
