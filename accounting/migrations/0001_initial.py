import decimal
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("billing", "0002_invoiceitem_source_key"),
    ]
    operations = [
        migrations.CreateModel(
            name="CashSession",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("opened_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("opening_balance", models.DecimalField(decimal_places=2, default=decimal.Decimal("0.00"), max_digits=14, validators=[django.core.validators.MinValueValidator(0)])),
                ("closing_balance", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True, validators=[django.core.validators.MinValueValidator(0)])),
                ("status", models.CharField(choices=[("OPEN", "مفتوح"), ("CLOSED", "مغلق")], db_index=True, default="OPEN", max_length=8)),
                ("notes", models.TextField(blank=True)),
                ("closed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cash_sessions_closed", to=settings.AUTH_USER_MODEL)),
                ("opened_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cash_sessions_opened", to=settings.AUTH_USER_MODEL)),
            ], options={"ordering": ["-opened_at"], "verbose_name": "وردية صندوق", "verbose_name_plural": "ورديات الصندوق"},
        ),
        migrations.CreateModel(
            name="CashMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("direction", models.CharField(choices=[("IN", "قبض"), ("OUT", "صرف")], max_length=3)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))])),
                ("description", models.CharField(max_length=255)),
                ("is_voided", models.BooleanField(default=False)),
                ("void_reason", models.CharField(blank=True, max_length=255)),
                ("payment", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cash_movement", to="billing.payment")),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cash_movements_recorded", to=settings.AUTH_USER_MODEL)),
                ("session", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="accounting.cashsession")),
            ], options={"ordering": ["-created_at"], "verbose_name": "حركة صندوق", "verbose_name_plural": "حركات الصندوق"},
        ),
        migrations.CreateModel(
            name="Expense",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("category", models.CharField(max_length=100)),
                ("description", models.CharField(max_length=255)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[django.core.validators.MinValueValidator(decimal.Decimal("0.01"))])),
                ("spent_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("is_voided", models.BooleanField(default=False)),
                ("void_reason", models.CharField(blank=True, max_length=255)),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="expenses_recorded", to=settings.AUTH_USER_MODEL)),
                ("session", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="expenses", to="accounting.cashsession")),
            ], options={"ordering": ["-spent_at"], "verbose_name": "مصروف", "verbose_name_plural": "المصروفات"},
        ),
        migrations.AddConstraint(model_name="cashsession", constraint=models.UniqueConstraint(condition=models.Q(("status", "OPEN")), fields=("status",), name="accounting_one_open_cash_session")),
    ]
