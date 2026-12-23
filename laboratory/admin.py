from django.contrib import admin
from .models import LabOrder, LabOrderItem, LabTest


@admin.register(LabTest)
class LabTestAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "specimen", "price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name")


class LabOrderItemInline(admin.TabularInline):
    model = LabOrderItem
    extra = 0
    readonly_fields = ("entered_by", "verified_by", "verified_at")


@admin.register(LabOrder)
class LabOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "ordered_by", "priority", "status", "created_at")
    list_filter = ("status", "priority", "created_at")
    search_fields = ("patient__full_name", "patient__medical_number")
    inlines = (LabOrderItemInline,)
