from django.db import migrations

MODELS = [
    ("departments", "Clinic"),
    ("medical_records", "Visit"),
    ("laboratory", "LabOrder"),
    ("radiology", "RadiologyOrder"),
    ("referrals", "Referral"),
    ("followups", "FollowUp"),
    ("pharmacy", "Prescription"),
    ("pharmacy", "StockBatch"),
    ("pharmacy", "PurchaseOrder"),
    ("pharmacy", "Supplier"),
]


def backfill(apps, schema_editor):
    Branch = apps.get_model("core", "Branch")
    main = Branch.objects.filter(is_main=True).first() or Branch.objects.order_by("pk").first()
    if main is None:
        main = Branch.objects.create(name="الفرع الرئيسي", is_main=True)
    for app, model in MODELS:
        apps.get_model(app, model).objects.filter(branch__isnull=True).update(branch=main)
    # موظفون قدامى بلا فرع محدد يُنسبون للفرع الرئيسي (كي يظهروا لمدير الفرع الرئيسي)
    User = apps.get_model("accounts", "User")
    for user in User.objects.exclude(role__in=["PATIENT", "ADMIN"]).filter(branches__isnull=True):
        user.branches.add(main)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0005_backfill_patient_branch"),
        ("accounts", "0013_user_is_branch_manager"),
        ("departments", "0002_clinic_branch"),
        ("medical_records", "0005_visit_branch"),
        ("laboratory", "0003_laborder_branch"),
        ("radiology", "0004_radiologyorder_branch"),
        ("referrals", "0003_referral_branch"),
        ("followups", "0002_followup_branch"),
        ("pharmacy", "0007_branches"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
