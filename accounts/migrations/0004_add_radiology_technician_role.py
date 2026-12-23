from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_add_pharmacist_role")]
    operations = [
        migrations.AlterField(
            model_name="user", name="role",
            field=models.CharField(
                choices=[
                    ("ADMIN", "مدير النظام"), ("RECEPTIONIST", "موظف الاستقبال"),
                    ("DOCTOR", "الطبيب"), ("NURSE", "الممرض"),
                    ("FOLLOWUP_STAFF", "موظف المتابعة"), ("ACCOUNTANT", "المحاسب"),
                    ("PATIENT", "المريض"), ("LAB_TECHNICIAN", "فني المختبر"),
                    ("PHARMACIST", "الصيدلي"), ("RADIOLOGY_TECHNICIAN", "فني الأشعة"),
                ], max_length=20, verbose_name="الدور الوظيفي",
                help_text="يحدد صلاحيات المستخدم ضمن النظام وفق مصفوفة الصلاحيات المعتمدة.",
            ),
        ),
    ]
