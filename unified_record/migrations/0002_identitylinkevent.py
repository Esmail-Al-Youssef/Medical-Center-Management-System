import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models



class Migration(migrations.Migration):
    dependencies = [
        ("unified_record", "0001_initial"),
        ("patients", "0007_backfill_hospital_identity"),
        ("core", "0015_branch_name_unique_per_hospital"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="IdentityLinkEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("details", models.CharField(blank=True, max_length=255)),
                ("at", models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ("action", models.CharField(max_length=8)),
                ("verification_basis", models.CharField(blank=True, max_length=20)),
                ("consent_basis", models.CharField(blank=True, max_length=255)),
                ("actor", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("from_identity", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="patients.patientidentity")),
                ("hospital", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.hospital")),
                ("identity", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="patients.patientidentity")),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="patients.patient")),
                ("source_hospital", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.hospital")),
            ],
            options={"ordering": ["-at", "-id"], "abstract": False},
        ),
    ]
