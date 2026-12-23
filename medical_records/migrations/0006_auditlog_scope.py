import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("medical_records", "0005_visit_branch"),
        ("core", "0015_branch_name_unique_per_hospital"),
    ]

    operations = [
        migrations.AddField(
            model_name="auditlog",
            name="hospital",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.hospital", verbose_name="المستشفى"),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="branch",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.branch", verbose_name="الفرع"),
        ),
        migrations.AddField(
            model_name="auditlog",
            name="outcome",
            field=models.CharField(default="OK", max_length=10, verbose_name="النتيجة"),
        ),
        migrations.AddIndex(
            model_name="auditlog",
            index=models.Index(fields=["hospital", "created_at"], name="audit_hospital_created_idx"),
        ),
        migrations.AddIndex(
            model_name="auditlog",
            index=models.Index(fields=["hospital", "model_name"], name="audit_hospital_model_idx"),
        ),
    ]
