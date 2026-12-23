from django.contrib import admin
from .models import CashSession, CashMovement, Expense

class CashMovementInline(admin.TabularInline):
    model = CashMovement
    extra = 0
    can_delete = False
    readonly_fields = ("session", "direction", "amount", "description", "payment", "recorded_by", "is_voided", "void_reason")

@admin.register(CashSession)
class CashSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "opened_by", "opened_at", "opening_balance", "closing_balance")
    list_filter = ("status",)
    readonly_fields = ("opened_by", "opened_at", "closed_by", "closed_at", "opening_balance", "closing_balance")
    inlines = [CashMovementInline]
    def has_add_permission(self, request): return False
    def has_delete_permission(self, request, obj=None): return False

@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("description", "category", "amount", "spent_at", "session", "recorded_by", "is_voided")
    list_filter = ("category", "is_voided")
    readonly_fields = ("category", "description", "amount", "spent_at", "session", "recorded_by", "is_voided", "void_reason")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

@admin.register(CashMovement)
class CashMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "session", "direction", "amount", "description", "recorded_by", "is_voided")
    list_filter = ("direction", "is_voided")
    readonly_fields = ("session", "direction", "amount", "description", "payment", "recorded_by", "is_voided", "void_reason")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

from .models import SupplierBill, SupplierSettlement


class SupplierSettlementInline(admin.TabularInline):
    model = SupplierSettlement
    extra = 0
    can_delete = False
    readonly_fields = ("bill", "cash_movement", "amount", "recorded_by", "created_at")


@admin.register(SupplierBill)
class SupplierBillAdmin(admin.ModelAdmin):
    list_display = ("id", "purchase_order", "total_amount", "status", "created_at")
    list_filter = ("status",)
    readonly_fields = ("purchase_order", "total_amount", "status", "created_at", "updated_at")
    inlines = [SupplierSettlementInline]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(SupplierSettlement)
class SupplierSettlementAdmin(admin.ModelAdmin):
    list_display = ("bill", "amount", "cash_movement", "recorded_by", "created_at")
    readonly_fields = ("bill", "cash_movement", "amount", "recorded_by", "created_at", "updated_at")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
