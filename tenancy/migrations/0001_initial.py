import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("accounts", "0015_manageraccess"),
        ("core", "0011_backfill_hospital"),
    ]

    operations = [
        migrations.CreateModel(
            name="HospitalMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                (
                    "role",
                    models.CharField(
                        choices=[("PRIMARY", "مدير أساسي"), ("ASSISTANT", "مدير مساعد"), ("STAFF", "موظف")],
                        default="STAFF",
                        max_length=10,
                        verbose_name="الصفة في المستشفى",
                    ),
                ),
                (
                    "hospital",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="memberships",
                        to="core.hospital",
                        verbose_name="المستشفى",
                    ),
                ),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="hospital_membership",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="المستخدم",
                    ),
                ),
            ],
            options={
                "verbose_name": "عضوية مستشفى",
                "verbose_name_plural": "عضويات المستشفيات",
            },
        ),
        migrations.AddConstraint(
            model_name="hospitalmembership",
            constraint=models.UniqueConstraint(
                condition=models.Q(("role", "PRIMARY")), fields=("hospital",), name="tenancy_single_primary_per_hospital"
            ),
        ),
    ]
