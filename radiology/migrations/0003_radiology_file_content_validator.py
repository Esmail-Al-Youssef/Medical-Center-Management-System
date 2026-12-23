import radiology.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("radiology", "0002_validate_uploaded_files")]

    operations = [
        migrations.AlterField(
            model_name="radiologyorder",
            name="image_file",
            field=models.FileField(
                blank=True,
                null=True,
                upload_to="radiology/%Y/%m/",
                validators=[
                    radiology.validators.validate_radiology_extension,
                    radiology.validators.validate_radiology_file_size,
                    radiology.validators.validate_radiology_file_content,
                ],
                verbose_name="ملف الصورة أو التقرير",
            ),
        ),
    ]
