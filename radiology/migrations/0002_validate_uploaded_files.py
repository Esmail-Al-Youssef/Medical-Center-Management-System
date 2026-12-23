import radiology.validators
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('radiology', '0001_initial')]
    operations = [
        migrations.AlterField(
            model_name='radiologyorder',
            name='image_file',
            field=models.FileField(blank=True, null=True, upload_to='radiology/%Y/%m/', validators=[radiology.validators.validate_radiology_extension, radiology.validators.validate_radiology_file_size], verbose_name='ملف الصورة أو التقرير'),
        ),
    ]
