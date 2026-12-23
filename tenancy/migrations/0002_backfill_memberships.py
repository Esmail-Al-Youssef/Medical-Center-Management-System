from django.db import migrations

OWNER_ROLE = "ADMIN"


def forwards(apps, schema_editor):
    """عضويات آمنة بلا تخمين (يعمل فقط عند وجود مستشفى واحد بالضبط، وإلا لا يُسند شيء):

    - لا يُختار مدير أساسي (لا بالأقدمية ولا بالفرع الرئيسي): الأساسي يُعيَّنه المالك صراحةً
      (python manage.py set_primary_manager).
    - لا يُمنح أحد كل الفروع: يُحتفظ بالتعيينات الواضحة الموجودة فقط.
    - مدير فرع (ADMIN + is_branch_manager) له تعيين واحد على الأقل ضمن فروع المستشفى: عضوية ASSISTANT بفروعه المعيّنة نفسها.
    - موظف له تعيين واحد على الأقل ضمن فروع المستشفى: عضوية STAFF.
    - من لا تعيين له، أو تعيينه خارج المستشفى، أو تعيينه مختلط: لا عضوية (لا يرى شيئاً) ويظهر في تقرير المراجعة.
    - مدير النظام (ADMIN بلا is_branch_manager) = مالك المنصة: بلا عضوية."""
    User = apps.get_model("accounts", "User")
    Hospital = apps.get_model("core", "Hospital")
    Branch = apps.get_model("core", "Branch")
    Membership = apps.get_model("tenancy", "HospitalMembership")
    hospitals = list(Hospital.objects.all()[:2])
    if len(hospitals) != 1:
        return
    hospital = hospitals[0]
    inside = set(Branch.objects.filter(hospital=hospital).values_list("pk", flat=True))
    for user in User.objects.exclude(role="PATIENT").exclude(is_superuser=True).order_by("pk"):
        if user.role == OWNER_ROLE and not user.is_branch_manager:
            continue
        if Membership.objects.filter(user=user).exists():
            continue
        assigned = set(user.branches.values_list("pk", flat=True))
        if not assigned or not assigned <= inside:
            continue  # مجهول أو مختلط: مسار المراجعة
        role = "ASSISTANT" if user.role == OWNER_ROLE else "STAFF"
        Membership.objects.create(user=user, hospital=hospital, role=role)


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
