import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("referrals", "0002_referral_status_history_changed_by_related_name"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="referral",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="referrals", to="core.branch", verbose_name="الفرع"
            ),
        ),
    ]
