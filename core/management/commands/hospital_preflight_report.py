"""
تقرير ما قبل الترحيل إلى هيكل «مستشفى ← فروع» (المرحلة 0) — قراءة فقط.

لا يكتب هذا الأمر أي شيء في قاعدة البيانات: كل الاستعلامات SELECT داخل
معاملة مضبوطة READ ONLY على PostgreSQL. هدفه إعطاء صورة دقيقة عن البيانات
الحالية قبل أي هجرة، وحفظ أرقام مرجعية تُقارَن بها الأعداد بعد الترحيل.

الاستخدام:
    python manage.py hospital_preflight_report
    python manage.py hospital_preflight_report --output backups/preflight_before.json

الأعداد لا تتضمن أسماء مرضى أو بيانات طبية، فقط أعداداً وأسماء مستخدمين/فروع.
"""

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Count
from django.db.models import F as models_F

from accounts.models import User, UserRole
from core.models import Branch, Hospital
from tenancy.models import HospitalMembership, MembershipRole


def _branch_fks(model):
    """حقول المفتاح الخارجي المباشرة نحو core.Branch في نموذج ما."""
    return [
        f for f in model._meta.concrete_fields
        if f.is_relation and f.many_to_one and f.related_model is Branch
    ]


class Command(BaseCommand):
    help = "تقرير قراءة فقط عن الفروع والمستخدمين والسجلات قبل ترحيل البيانات إلى هيكل المستشفى."

    def add_arguments(self, parser):
        parser.add_argument("--output", default="", help="مسار ملف JSON لحفظ الأرقام المرجعية (اختياري).")

    def handle(self, *args, **options):
        out = self.stdout
        report = {"generated_at": datetime.now(timezone.utc).isoformat(), "findings": []}
        findings = report["findings"]

        # القراءة فقط تُفرض على مستوى المعاملة حين يبدأ الأمر معاملته بنفسه
        # (التشغيل الفعلي). داخل معاملة خارجية (الاختبارات) لا يسمح PostgreSQL
        # بضبطها بعد أول استعلام، وكل الاستعلامات هنا SELECT على أي حال.
        enforce_read_only = connection.vendor == "postgresql" and not connection.in_atomic_block
        with transaction.atomic():
            if enforce_read_only:
                with connection.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
            self._hospitals(report, findings)
            self._branches(report, findings)
            self._users(report, findings)
            self._tenant_tables(report, findings)
            self._patients(report, findings)
            self._assistants(report, findings)
            self._ownership(report, findings)
            self._integrations(report, findings)
            self._audit(report, findings)
            self._other(report, findings)
            self._row_counts(report)

        out.write("")
        out.write("=" * 60)
        out.write("خلاصة الملاحظات التي تحتاج قراراً أو مراجعة:")
        if findings:
            for item in findings:
                out.write(f"  ! {item}")
        else:
            out.write("  لا توجد ملاحظات.")
        out.write("")
        out.write("هذا التقرير قراءة فقط ولم يغيّر أي بيانات.")

        if options["output"]:
            with open(options["output"], "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2, default=str)
            out.write(f"تم حفظ الأرقام المرجعية في: {options['output']}")

    # ------------------------------------------------------------------
    def _heading(self, text):
        self.stdout.write("")
        self.stdout.write(f"== {text} ==")

    def _hospitals(self, report, findings):
        """فحوص هيكل المستشفيات (قراءة فقط): 1-11 و14 و16 من قائمة الفحوص المعتمدة."""
        self._heading("هيكل المستشفيات")
        hospitals = list(Hospital.objects.order_by("pk"))
        self.stdout.write(f"  عدد المستشفيات: {len(hospitals)}")
        info = {"hospital_count": len(hospitals), "hospitals": []}
        if len(hospitals) > 1:
            findings.append(f"{len(hospitals)} مستشفى: لا تُدمج ولا تُحذف تلقائياً؛ مراجعة بشرية.")
        if not hospitals:
            findings.append("لا يوجد أي مستشفى (النظام الجديد يبدأ بإنشاء مستشفى من لوحة المالك).")

        orphans = list(Branch.objects.filter(hospital__isnull=True).values_list("pk", "name"))
        info["orphan_branches"] = orphans
        self.stdout.write(f"  فروع بلا مستشفى: {len(orphans)}")
        if orphans:
            findings.append(f"{len(orphans)} فرع بلا مستشفى: حدّد مستشفاها صراحةً (assign_legacy_hospital).")

        for h in hospitals:
            branches = list(Branch.objects.filter(hospital=h))
            mains = [b for b in branches if b.is_main]
            primaries = list(HospitalMembership.objects.filter(hospital=h, role=MembershipRole.PRIMARY).values_list("user__username", flat=True))
            assistants = list(HospitalMembership.objects.filter(hospital=h, role=MembershipRole.ASSISTANT).values_list("user__username", flat=True))
            row = {"id": h.pk, "name": h.name, "branches": len(branches), "main_branches": len(mains),
                   "primary_managers": primaries, "assistants": assistants}
            info["hospitals"].append(row)
            self.stdout.write(
                f"  #{h.pk} {h.name} | فروع {len(branches)} | رئيسي {len(mains)} | أساسي: {', '.join(primaries) or 'لا أحد'} | مساعدون: {len(assistants)}"
            )
            if not branches:
                findings.append(f"المستشفى «{h.name}» بلا فروع.")
            if len(mains) == 0 and branches:
                findings.append(f"المستشفى «{h.name}» بلا فرع رئيسي.")
            if len(mains) > 1:
                findings.append(f"المستشفى «{h.name}» فيه {len(mains)} فرع رئيسي.")
            if not primaries:
                findings.append(f"المستشفى «{h.name}» بلا مدير أساسي (يعيّنه المالك: set_primary_manager).")
            if len(primaries) > 1:
                findings.append(f"المستشفى «{h.name}» فيه أكثر من مدير أساسي.")

        # تعيينات عابرة للمستشفيات، وحسابات بلا عضوية
        cross = []
        for m in HospitalMembership.objects.select_related("user", "hospital"):
            bad = m.user.branches.exclude(hospital=m.hospital)
            if bad.exists():
                cross.append(f"{m.user.username}: {', '.join(bad.values_list('name', flat=True))}")
        info["cross_hospital_assignments"] = cross
        if cross:
            findings.append("تعيينات فروع عابرة للمستشفيات: " + " | ".join(cross[:10]))
        no_membership = list(
            User.objects.exclude(role=UserRole.PATIENT).exclude(is_superuser=True)
            .exclude(role=UserRole.ADMIN, is_branch_manager=False)
            .filter(hospital_membership__isnull=True).values_list("username", flat=True)
        )
        info["users_without_membership"] = no_membership
        self.stdout.write(f"  حسابات موظفين بلا عضوية مستشفى (لا يمكن إسنادها): {len(no_membership)}")
        if no_membership:
            findings.append(f"{len(no_membership)} حساب بلا عضوية: {', '.join(no_membership[:20])}")

        # سجلات بفرع لا يطابق مستشفاها (المريض) وسجلات بلا فرع واضح
        from patients.models import Patient

        mismatch = Patient._base_manager.filter(hospital__isnull=False, branch__isnull=False).exclude(branch__hospital=models_F("hospital")).count()
        undetermined = Patient._base_manager.filter(hospital__isnull=True).count()
        no_branch = Patient._base_manager.filter(branch__isnull=True).count()
        info["patients"] = {"hospital_branch_mismatch": mismatch, "hospital_undeterminable": undetermined, "without_branch": no_branch}
        self.stdout.write(f"  مرضى: عدم اتساق مستشفى/فرع {mismatch} | مستشفى غير محدد {undetermined} | بلا فرع {no_branch}")
        if mismatch:
            findings.append(f"{mismatch} مريض مستشفاه لا يطابق مستشفى فرعه.")
        if undetermined:
            findings.append(f"{undetermined} مريض لا يمكن تحديد مستشفاه (لن يُسنَد بالتخمين).")

        # جداول بلا نطاق مستشفى/فرع مباشر (للمراجعة)
        unscoped_models = []
        for model in apps.get_models():
            if model._meta.app_label in ("auth", "contenttypes", "sessions", "admin", "messages"):
                continue
            names = {f.name for f in model._meta.concrete_fields}
            if not _branch_fks(model) and "hospital" not in names and not model._meta.auto_created:
                unscoped_models.append(model._meta.label)
        info["models_without_direct_scope"] = unscoped_models
        self.stdout.write(f"  نماذج بلا حقل مستشفى/فرع مباشر (تعتمد على أب أو مرجعية): {len(unscoped_models)}")
        # تعارض ملكية: مريض معرّف في known_branches يعبر مستشفى
        crossing = Patient.known_branches.through.objects.exclude(branch__hospital=models_F("patient__hospital")).filter(patient__hospital__isnull=False).count()
        info["known_branches_crossing_hospitals"] = crossing
        if crossing:
            findings.append(f"{crossing} رابط مشاركة مريض يعبر حدود المستشفى (تعارض ملكية، يُراجع بشرياً).")
        report["hospital_structure"] = info

    def _branches(self, report, findings):
        self._heading("الفروع")
        branches = list(Branch.objects.order_by("-is_main", "name"))
        rows = []
        for b in branches:
            managers = list(
                User.objects.filter(role=UserRole.ADMIN, is_branch_manager=True, branches=b)
                .values_list("username", flat=True)
            )
            staff_n = User.objects.filter(branches=b).exclude(role__in=[UserRole.PATIENT]).count()
            rows.append({
                "id": b.pk, "name": b.name, "governorate": b.governorate, "active": b.is_active,
                "main": b.is_main, "managers": managers, "assigned_users": staff_n,
            })
            self.stdout.write(
                f"  #{b.pk} {b.name} | محافظة: {b.governorate or '-'} | "
                f"{'نشط' if b.is_active else 'معطّل'}{' | رئيسي' if b.is_main else ''} | "
                f"مدراء: {', '.join(managers) or 'لا أحد'} | موظفون معيّنون: {staff_n}"
            )
        report["branches"] = rows
        report["note_branches"] = "فحوص الفرع الرئيسي والمدير الأساسي تتم لكل مستشفى (قسم هيكل المستشفيات)، لا على مستوى المنصة."

    def _users(self, report, findings):
        self._heading("المستخدمون")
        by_role = Counter(User.objects.values_list("role", flat=True))
        for role, n in sorted(by_role.items()):
            self.stdout.write(f"  {role}: {n}")
        report["users_by_role"] = dict(by_role)

        sys_admins = list(
            User.objects.filter(role=UserRole.ADMIN, is_branch_manager=False).values_list("username", flat=True)
        )
        managers = User.objects.filter(role=UserRole.ADMIN, is_branch_manager=True)
        self.stdout.write(f"  مدير النظام (المرشح لمالك المنصة): {', '.join(sys_admins) or 'لا أحد'}")
        self.stdout.write(f"  مدراء الفروع: {managers.count()}")
        report["system_admins"] = sys_admins
        if not sys_admins and not User.objects.filter(is_superuser=True).exists():
            findings.append("لا يوجد حساب مالك منصة (superuser أو مدير نظام).")

        # تعدد المديرين على فرع واحد، أو تعدد فروع المدير، ليسا خطأ بحد ذاتهما: لا نُصدر ملاحظة عليهما.
        report["managers_branch_counts"] = {m.username: m.branches.count() for m in managers.prefetch_related("branches")}

        staff_qs = User.objects.exclude(role__in=[UserRole.ADMIN, UserRole.PATIENT]).annotate(bn=Count("branches"))
        no_assign = list(staff_qs.filter(bn=0).values_list("username", flat=True))
        multi_assign = list(staff_qs.filter(bn__gt=1).values_list("username", flat=True))
        self.stdout.write(f"  موظفون بلا أي تعيين فروع (لا يُمنحون شيئاً تلقائياً: قائمة مراجعة): {len(no_assign)}")
        self.stdout.write(f"  موظفون معيّنون على أكثر من فرع: {len(multi_assign)}")
        report["staff_without_branches"] = no_assign
        report["staff_with_multiple_branches"] = multi_assign
        if no_assign:
            findings.append(
                f"{len(no_assign)} موظفاً بلا تعيين فروع: لن يُمنحوا أي فرع تلقائياً، ويحتاجون تعييناً صريحاً بقرار المالك: "
                + "، ".join(no_assign[:20]) + (" ..." if len(no_assign) > 20 else "")
            )

        patient_users = User.objects.filter(role=UserRole.PATIENT).count()
        self.stdout.write(f"  حسابات بوابة المرضى: {patient_users}")

    def _tenant_tables(self, report, findings):
        self._heading("الجداول التي تحمل حقل فرع (branch)")
        tables = {}
        for model in apps.get_models():
            fks = _branch_fks(model)
            if not fks:
                continue
            base = model._base_manager
            total = base.count()
            for f in fks:
                null_n = base.filter(**{f"{f.name}__isnull": True}).count()
                per_branch = dict(
                    base.filter(**{f"{f.name}__isnull": False})
                    .values_list(f.name).annotate(n=Count("pk")).order_by()
                )
                key = f"{model._meta.label}.{f.name}"
                tables[key] = {"total": total, "null": null_n, "per_branch": {str(k): v for k, v in per_branch.items()}}
                self.stdout.write(f"  {key}: الكل {total} | بلا فرع {null_n} | حسب الفرع {dict(per_branch)}")
                if null_n:
                    findings.append(f"{key}: {null_n} سجل بلا فرع (يبقى بلا فرع، ويُنسب للمستشفى فقط).")
        report["tenant_tables"] = tables

    def _patients(self, report, findings):
        self._heading("المرضى")
        from patients.models import Patient

        base = Patient._base_manager
        total = base.count()
        no_nid = base.filter(national_id__isnull=True).count() + base.filter(national_id="").count()
        self.stdout.write(f"  الإجمالي: {total} | بلا رقم وطني: {no_nid}")
        dup_groups = (
            base.values("full_name", "mother_name", "birth_date").annotate(n=Count("pk")).filter(n__gt=1).count()
        )
        self.stdout.write(f"  مجموعات مرضى متطابقة الاسم+الأم+الميلاد (للعرض فقط، لا دمج): {dup_groups}")
        shared = Patient.known_branches.through.objects.count()
        self.stdout.write(f"  روابط مشاركة المريض بين الفروع (known_branches): {shared}")
        report["patients"] = {"total": total, "without_national_id": no_nid,
                              "possible_duplicate_groups": dup_groups, "known_branches_links": shared}
        if dup_groups:
            findings.append(f"{dup_groups} مجموعة مرضى مكررة محتملة داخل المستشفى (تُترك كما هي ولا تُدمج آلياً).")

    def _assistants(self, report, findings):
        """المديرون المساعدون: فروعهم داخل مستشفاهم، ولهم صلاحيات صريحة (الافتراضي: لا شيء)."""
        from accounts.models import ManagerAccess

        self._heading("المديرون المساعدون")
        rows = []
        for m in HospitalMembership.objects.filter(role=MembershipRole.ASSISTANT).select_related("user", "hospital"):
            u = m.user
            n_branches = u.branches.count()
            outside = u.branches.exclude(hospital=m.hospital).count()
            grants = ManagerAccess.objects.filter(user=u, allowed=True).count()
            rows.append({"user": u.username, "hospital": m.hospital_id, "branches": n_branches, "outside_hospital": outside, "granted_features": grants})
            self.stdout.write(f"  {u.username} @ {m.hospital.name}: فروع {n_branches} | خارج المستشفى {outside} | صلاحيات ممنوحة {grants}")
            if n_branches == 0:
                findings.append(f"المساعد {u.username} بلا فروع (لا يصل لأي فرع).")
            if outside:
                findings.append(f"المساعد {u.username} معيّن على {outside} فرع خارج مستشفاه.")
            if not (u.role == UserRole.ADMIN and u.is_branch_manager):
                findings.append(f"المساعد {u.username} ليس بدور مدير فرع (تعارض عضوية/دور).")
        report["assistants"] = rows
        stray = list(
            User.objects.filter(role=UserRole.ADMIN, is_branch_manager=True, hospital_membership__isnull=True)
            .values_list("username", flat=True)
        )
        report["managers_without_membership"] = stray
        if stray:
            findings.append("مدراء فروع بلا عضوية مستشفى (لا صلاحية لهم حتى يعيّنهم المالك): " + "، ".join(stray[:20]))

    def _ownership(self, report, findings):
        """اتساق الملكية: كل نموذج فيه فرع ومريض ← مستشفى المريض = مستشفى الفرع؛ وكل علاقة M2M نحو الفروع."""
        from patients.models import Patient

        self._heading("اتساق الملكية بين السجلات")
        mismatches = {}
        for model in apps.get_models():
            if model._meta.auto_created or model is Patient:
                continue
            bfks = _branch_fks(model)
            pfks = [f for f in model._meta.concrete_fields if f.is_relation and f.many_to_one and f.related_model is Patient]
            for bf in bfks:
                for pf in pfks:
                    n = (
                        model._base_manager.filter(**{f"{bf.name}__isnull": False, f"{pf.name}__hospital__isnull": False})
                        .exclude(**{f"{bf.name}__hospital": models_F(f"{pf.name}__hospital")}).count()
                    )
                    key = f"{model._meta.label}.{bf.name}~{pf.name}"
                    mismatches[key] = n
                    if n:
                        findings.append(f"{key}: {n} سجل مستشفى فرعه ≠ مستشفى مريضه (تُراجع بشرياً، لا تُصحَّح بالتخمين).")
        report["ownership_mismatches"] = mismatches
        self.stdout.write(f"  أزواج (فرع، مريض) المفحوصة: {len(mismatches)} | مخالفات: {sum(mismatches.values())}")

        m2m = {}
        for model in apps.get_models():
            for f in model._meta.local_many_to_many:
                m2m[f"{model._meta.label}.{f.name}"] = f.remote_field.through._base_manager.count()
        report["m2m_row_counts"] = m2m
        self.stdout.write(f"  علاقات M2M: {len(m2m)}")

        # مرضى/زيارات/فواتير ... بلا نطاق واضح
        unclear = {}
        for model in apps.get_models():
            if model._meta.auto_created:
                continue
            bfks = _branch_fks(model)
            names = {f.name for f in model._meta.concrete_fields}
            if bfks and "hospital" not in names:
                for bf in bfks:
                    n = model._base_manager.filter(**{f"{bf.name}__isnull": True}).count()
                    if n:
                        unclear[f"{model._meta.label}.{bf.name}"] = n
        patients_no_hospital = Patient._base_manager.filter(hospital__isnull=True).count()
        if patients_no_hospital:
            unclear["patients.Patient.hospital"] = patients_no_hospital
        report["records_without_clear_scope"] = unclear
        # قائمة مصالحة آمنة: معرفات فقط (بلا أسماء/بيانات طبية) لمرضى لا تُحدَّد ملكيتهم؛ لا تُسنَد بالتخمين
        report["patient_reconciliation_ids"] = list(
            Patient._base_manager.filter(hospital__isnull=True).order_by("pk").values_list("pk", flat=True)[:1000]
        )
        self.stdout.write(f"  جداول فيها سجلات بلا نطاق واضح: {len(unclear)}")
        if unclear:
            findings.append("سجلات بلا نطاق واضح (قائمة مصالحة، لا إسناد بالتخمين): " + "، ".join(f"{k}={v}" for k, v in list(unclear.items())[:10]))

    def _integrations(self, report, findings):
        from integrations.models import ApiKey, WebhookEndpoint

        self._heading("مفاتيح API وروابط Webhook")
        info = {}
        for label, model in (("api_keys", ApiKey), ("webhooks", WebhookEndpoint)):
            total = model.objects.count()
            no_hospital = model.objects.filter(hospital__isnull=True).count()
            info[label] = {"total": total, "without_hospital": no_hospital}
            self.stdout.write(f"  {label}: الكل {total} | بلا مستشفى {no_hospital}")
            if no_hospital:
                findings.append(f"{label}: {no_hospital} بلا مستشفى (لا تصل لأي بيانات حتى يُسند صراحةً).")
        report["integrations"] = info

    def _audit(self, report, findings):
        from medical_records.models import AuditLog

        self._heading("سجل التدقيق")
        total = AuditLog.objects.count()
        no_h = AuditLog.objects.filter(hospital__isnull=True).count()
        bad = AuditLog.objects.filter(hospital__isnull=False, branch__isnull=False).exclude(branch__hospital=models_F("hospital")).count()
        report["audit_scope"] = {"total": total, "without_hospital": no_h, "hospital_branch_mismatch": bad}
        self.stdout.write(f"  الكل {total} | بلا مستشفى {no_h} | عدم اتساق {bad}")
        if bad:
            findings.append(f"سجل التدقيق: {bad} سجل مستشفاه ≠ مستشفى فرعه.")

    def _other(self, report, findings):
        self._heading("أخرى")
        from integrations.models import ApiKey

        keys = ApiKey.objects.count()
        active = ApiKey.objects.filter(is_active=True).count()
        self.stdout.write(f"  مفاتيح API: {keys} (فعالة: {active})")
        report["api_keys"] = {"total": keys, "active": active}

        from medical_records.models import AuditLog

        audit = AuditLog.objects.count()
        self.stdout.write(f"  سجلات التدقيق: {audit}")
        report["audit_logs"] = audit

    def _row_counts(self, report):
        self._heading("عدد الصفوف لكل جدول (مرجع للمقارنة بعد الترحيل)")
        counts = defaultdict(int)
        for model in sorted(apps.get_models(), key=lambda m: m._meta.label):
            counts[model._meta.label] = model._base_manager.count()
        for label, n in counts.items():
            self.stdout.write(f"  {label}: {n}")
        report["row_counts"] = dict(counts)
