from django.db import migrations


def backfill(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    main = Branch.objects.filter(is_main=True).first() or Branch.objects.order_by("pk").first()
    if main is None:
        main = Branch.objects.create(name="الفرع الرئيسي", is_main=True)
    for app_label, model in (("appointments", "Appointment"), ("reception", "CheckIn"), ("billing", "Invoice"), ("accounting", "CashSession")):
        apps.get_model(app_label, model).objects.filter(branch__isnull=True).update(branch=main)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_branch"),
        ("appointments", "0003_appointment_branch"),
        ("reception", "0002_checkin_branch"),
        ("billing", "0004_invoice_branch"),
        ("accounting", "0004_cashsession_branch"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
