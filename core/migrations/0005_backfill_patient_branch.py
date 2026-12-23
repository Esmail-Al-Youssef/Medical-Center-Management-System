from django.db import migrations


def backfill(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    main = Branch.objects.filter(is_main=True).first() or Branch.objects.order_by("pk").first()
    if main is None:
        main = Branch.objects.create(name="الفرع الرئيسي", is_main=True)
    apps.get_model("patients", "Patient").objects.filter(branch__isnull=True).update(branch=main)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_backfill_branch"),
        ("patients", "0004_patient_branch"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
