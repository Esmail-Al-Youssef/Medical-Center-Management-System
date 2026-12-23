from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ('patients', '0001_initial'),
        ('medical_records', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='RadiologyOrder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='تاريخ الإنشاء')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='تاريخ آخر تعديل')),
                ('modality', models.CharField(choices=[('XRAY', 'أشعة سينية'), ('ULTRASOUND', 'إيكو / موجات فوق صوتية'), ('CT', 'طبقي محوري'), ('MRI', 'رنين مغناطيسي'), ('OTHER', 'أخرى')], db_index=True, max_length=12, verbose_name='نوع التصوير')),
                ('body_site', models.CharField(max_length=160, verbose_name='موضع التصوير')),
                ('clinical_indication', models.TextField(verbose_name='الاستطباب السريري')),
                ('status', models.CharField(choices=[('REQUESTED', 'مطلوب'), ('IN_PROGRESS', 'قيد التنفيذ'), ('COMPLETED', 'مكتمل'), ('CANCELLED', 'ملغى')], db_index=True, default='REQUESTED', max_length=12, verbose_name='الحالة')),
                ('report', models.TextField(blank=True, verbose_name='تقرير الأشعة')),
                ('image_file', models.FileField(blank=True, null=True, upload_to='radiology/%Y/%m/', verbose_name='ملف الصورة أو التقرير')),
                ('completed_at', models.DateTimeField(blank=True, null=True, verbose_name='وقت الإكمال')),
                ('assigned_to', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='radiology_orders_assigned', to=settings.AUTH_USER_MODEL, verbose_name='الفني المسؤول')),
                ('completed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='radiology_orders_completed', to=settings.AUTH_USER_MODEL, verbose_name='اعتمد النتيجة')),
                ('requested_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='radiology_orders_requested', to=settings.AUTH_USER_MODEL, verbose_name='طلبه')),
                ('patient', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='radiology_orders', to='patients.patient', verbose_name='المريض')),
                ('visit', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='radiology_orders', to='medical_records.visit', verbose_name='الزيارة')),
            ],
            options={'verbose_name': 'طلب أشعة', 'verbose_name_plural': 'طلبات الأشعة', 'ordering': ['-created_at'], 'indexes': [models.Index(fields=['status', 'created_at'], name='rad_status_created_idx'), models.Index(fields=['patient', 'created_at'], name='rad_patient_created_idx')]},
        ),
    ]
