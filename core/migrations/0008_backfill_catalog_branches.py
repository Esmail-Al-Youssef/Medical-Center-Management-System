from django.db import migrations


def backfill(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    main = Branch.objects.filter(is_main=True).first() or Branch.objects.order_by("pk").first()
    if main is None:
        main = Branch.objects.create(name="الفرع الرئيسي", is_main=True)
    for label in ("departments.Specialty", "departments.Clinic", "laboratory.LabTest", "pharmacy.Medication", "pharmacy.Supplier"):
        model = apps.get_model(*label.split("."))
        model.objects.filter(branch__isnull=True).update(branch=main)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_branch_identity_and_access"),
        ("departments", "0003_specialty_branch"),
        ("laboratory", "0004_labtest_branch"),
        ("pharmacy", "0008_medication_branch"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
