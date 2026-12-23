from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounting", "0002_supplier_bills_and_settlements")]
    operations = [
        migrations.AlterField(model_name="cashsession", name="created_at", field=models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
        migrations.AlterField(model_name="cashsession", name="updated_at", field=models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
        migrations.AlterField(model_name="cashmovement", name="created_at", field=models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
        migrations.AlterField(model_name="cashmovement", name="updated_at", field=models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
        migrations.AlterField(model_name="expense", name="created_at", field=models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
        migrations.AlterField(model_name="expense", name="updated_at", field=models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
        migrations.AlterField(model_name="supplierbill", name="created_at", field=models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
        migrations.AlterField(model_name="supplierbill", name="updated_at", field=models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
        migrations.AlterField(model_name="suppliersettlement", name="created_at", field=models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
        migrations.AlterField(model_name="suppliersettlement", name="updated_at", field=models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
    ]
