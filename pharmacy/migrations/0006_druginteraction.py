from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pharmacy", "0005_stock_movement_postgresql_immutability"),
    ]

    operations = [
        migrations.CreateModel(
            name="DrugInteraction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")),
                ("drug_a", models.CharField(max_length=120, verbose_name="المادة الأولى")),
                ("drug_b", models.CharField(max_length=120, verbose_name="المادة الثانية")),
                ("severity", models.CharField(choices=[("MAJOR", "شديد"), ("MODERATE", "متوسط"), ("MINOR", "خفيف")], default="MAJOR", max_length=10, verbose_name="الشدة")),
                ("note", models.CharField(blank=True, max_length=300, verbose_name="الأثر والتوصية")),
            ],
            options={
                "verbose_name": "تداخل دوائي",
                "verbose_name_plural": "التداخلات الدوائية",
            },
        ),
        migrations.AddConstraint(
            model_name="druginteraction",
            constraint=models.UniqueConstraint(fields=("drug_a", "drug_b"), name="drug_interaction_pair_unique"),
        ),
    ]
