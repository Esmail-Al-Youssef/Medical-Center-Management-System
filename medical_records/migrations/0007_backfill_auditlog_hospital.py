from django.db import migrations


def forwards(apps, schema_editor):
    """يسند المستشفى للسجلات القديمة فقط عندما يكون موثوقاً: منفِّذها له عضوية مستشفى. غير ذلك يبقى بلا مستشفى (لا تخمين)."""
    AuditLog = apps.get_model("medical_records", "AuditLog")
    Membership = apps.get_model("tenancy", "HospitalMembership")
    for membership in Membership.objects.all():
        AuditLog.objects.filter(hospital__isnull=True, performed_by_id=membership.user_id).update(hospital_id=membership.hospital_id)


class Migration(migrations.Migration):
    dependencies = [
        ("medical_records", "0006_auditlog_scope"),
        ("tenancy", "0002_backfill_memberships"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
