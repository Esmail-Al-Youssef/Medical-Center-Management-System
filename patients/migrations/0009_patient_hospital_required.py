from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("patients", "0008_check_patient_ownership")]
    operations = [
        migrations.AddConstraint(
            model_name="patient",
            constraint=models.CheckConstraint(condition=models.Q(("hospital__isnull", False)), name="patients_patient_hospital_required"),
        ),
    ]
