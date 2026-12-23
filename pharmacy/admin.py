from django.contrib import admin
from .models import DrugInteraction, DispenseRecord, Medication, Prescription, PrescriptionItem, StockBatch, StockMovement


class StockBatchInline(admin.TabularInline):
    model = StockBatch
    extra = 0


@admin.register(Medication)
class MedicationAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "strength", "dosage_form", "is_active", "reorder_level", "sale_price")
    list_filter = ("is_active", "dosage_form")
    readonly_fields = ("sale_price",)
    search_fields = ("code", "name", "generic_name")


@admin.register(StockBatch)
class StockBatchAdmin(admin.ModelAdmin):
    list_display = ("medication", "batch_number", "expiry_date", "quantity", "supplier_name")
    list_filter = ("expiry_date",)
    search_fields = ("medication__name", "batch_number", "supplier_name")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 0
    readonly_fields = ("quantity_dispensed",)


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "prescribed_by", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("patient__full_name", "patient__medical_number")
    inlines = [PrescriptionItemInline]
    readonly_fields = ("status", "created_at", "updated_at")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(DispenseRecord)
class DispenseRecordAdmin(admin.ModelAdmin):
    list_display = ("prescription_item", "batch", "quantity", "dispensed_by", "created_at")
    readonly_fields = ("prescription_item", "batch", "quantity", "dispensed_by", "created_at", "updated_at")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False

from .models import PurchaseOrder, PurchaseOrderItem, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "contact_person", "phone", "email", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "contact_person", "phone", "email")


class PurchaseOrderItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 0
    readonly_fields = ("medication", "batch_number", "expiry_date", "quantity", "unit_cost")


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "supplier", "status", "created_by", "created_at", "received_at")
    list_filter = ("status", "created_at")
    search_fields = ("supplier__name",)
    readonly_fields = ("status", "created_by", "received_by", "received_at", "created_at", "updated_at")
    inlines = [PurchaseOrderItemInline]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("batch", "movement_type", "direction", "quantity", "recorded_by", "created_at")
    list_filter = ("movement_type", "direction", "created_at")
    search_fields = ("batch__medication__name", "batch__batch_number")
    readonly_fields = ("batch", "movement_type", "direction", "quantity", "recorded_by", "dispense_record", "purchase_order_item", "created_at", "updated_at")
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(DrugInteraction)
class DrugInteractionAdmin(admin.ModelAdmin):
    list_display = ("drug_a", "drug_b", "severity", "note")
    list_filter = ("severity",)
    search_fields = ("drug_a", "drug_b", "note")
