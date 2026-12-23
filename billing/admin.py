from django.contrib import admin

from .models import Invoice, InvoiceItem, Payment


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    can_delete = False
    readonly_fields = ("description", "quantity", "unit_price", "source_key")

    def has_add_permission(self, request, obj=None):
        return False


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    can_delete = False
    readonly_fields = ("invoice", "amount", "method", "paid_at", "recorded_by", "is_voided", "voided_at", "void_reason")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "status", "display_total", "display_paid", "display_balance")
    list_filter = ("status",)
    search_fields = ("patient__full_name", "patient__medical_number")
    autocomplete_fields = ("patient", "visit")
    readonly_fields = ("patient", "visit", "status", "created_by", "created_at", "updated_at", "display_total", "display_paid", "display_balance")
    inlines = [InvoiceItemInline, PaymentInline]

    @admin.display(description="الإجمالي")
    def display_total(self, obj): return obj.total_amount

    @admin.display(description="المدفوع")
    def display_paid(self, obj): return obj.total_paid

    @admin.display(description="المتبقي")
    def display_balance(self, obj): return obj.balance_due

    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("invoice", "amount", "method", "paid_at", "is_voided", "recorded_by")
    list_filter = ("method", "is_voided")
    readonly_fields = ("invoice", "amount", "method", "paid_at", "recorded_by", "is_voided", "voided_at", "void_reason")

    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
