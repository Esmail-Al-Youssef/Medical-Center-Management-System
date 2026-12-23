import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("accounts", "0014_clear_superuser_branch_flag")]

    operations = [
        migrations.CreateModel(
            name="ManagerAccess",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("feature", models.CharField(max_length=30)),
                ("allowed", models.BooleanField(default=False)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="feature_access", to=settings.AUTH_USER_MODEL
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="manageraccess",
            constraint=models.UniqueConstraint(fields=("user", "feature"), name="uniq_manager_feature_access"),
        ),
    ]
