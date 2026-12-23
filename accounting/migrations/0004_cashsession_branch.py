import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0003_add_timestamp_verbose_names"),
        ("core", "0003_branch"),
    ]

    operations = [
        migrations.AddField(
            model_name="cashsession",
            name="branch",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cash_sessions", to="core.branch", verbose_name="الفرع"
            ),
        ),
        migrations.RemoveConstraint(model_name="cashsession", name="accounting_one_open_cash_session"),
        migrations.AddConstraint(
            model_name="cashsession",
            constraint=models.UniqueConstraint(
                condition=models.Q(("status", "OPEN")), fields=("branch",), name="accounting_one_open_cash_session_per_branch"
            ),
        ),
    ]
