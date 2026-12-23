import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """New table only (appointment reminders log); no existing table is touched."""

    dependencies = [
        ("appointments", "0001_initial"),
        ("notifications", "0002_alter_notification_external_send_failed"),
    ]

    operations = [
        migrations.CreateModel(
            name="AppointmentReminder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(default="H24", max_length=10, verbose_name="النوع")),
                ("status", models.CharField(choices=[("SENT", "أُرسل"), ("LOGGED", "سُجّل فقط (بلا مزوّد)"), ("FAILED", "فشل")], max_length=10, verbose_name="الحالة")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="الهاتف")),
                ("error", models.CharField(blank=True, max_length=255, verbose_name="الخطأ")),
                ("attempts", models.PositiveSmallIntegerField(default=1, verbose_name="عدد المحاولات")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reminders", to="appointments.appointment", verbose_name="الموعد")),
            ],
            options={
                "verbose_name": "تذكير موعد",
                "verbose_name_plural": "تذكيرات المواعيد",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="appointmentreminder",
            constraint=models.UniqueConstraint(fields=("appointment", "kind"), name="reminder_unique_per_kind"),
        ),
    ]
