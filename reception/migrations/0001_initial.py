from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ('patients', '0001_initial'),
        ('appointments', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='CheckIn',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='تاريخ الإنشاء')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='تاريخ آخر تعديل')),
                ('status', models.CharField(choices=[('WAITING', 'بانتظار الفرز'), ('TRIAGED', 'تم الفرز'), ('IN_CONSULTATION', 'داخل المعاينة'), ('COMPLETED', 'مكتمل'), ('CANCELLED', 'ملغى')], db_index=True, default='WAITING', max_length=20, verbose_name='الحالة')),
                ('priority', models.CharField(choices=[('ROUTINE', 'عادي'), ('URGENT', 'عاجل'), ('EMERGENCY', 'طارئ')], db_index=True, default='ROUTINE', max_length=12, verbose_name='الأولوية')),
                ('chief_complaint', models.CharField(blank=True, max_length=255, verbose_name='سبب المراجعة')),
                ('triage_notes', models.TextField(blank=True, verbose_name='ملاحظات الفرز')),
                ('arrived_at', models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='وقت الوصول')),
                ('appointment', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='checkin', to='appointments.appointment', verbose_name='الموعد')),
                ('patient', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='checkins', to='patients.patient', verbose_name='المريض')),
                ('registered_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='patient_checkins_registered', to=settings.AUTH_USER_MODEL, verbose_name='سجله')),
                ('triaged_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='patient_checkins_triaged', to=settings.AUTH_USER_MODEL, verbose_name='أجرى الفرز')),
            ],
            options={'verbose_name': 'تسجيل وصول مريض', 'verbose_name_plural': 'سجل الوصول وقائمة الانتظار', 'ordering': ['-priority', 'arrived_at'], 'indexes': [models.Index(fields=['status', 'priority', 'arrived_at'], name='recept_queue_idx')]},
        ),
    ]
