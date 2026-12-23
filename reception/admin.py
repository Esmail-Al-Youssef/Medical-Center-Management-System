from django.contrib import admin
from .models import CheckIn

@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "status", "priority", "arrived_at", "registered_by")
    list_filter = ("status", "priority", "arrived_at")
    search_fields = ("patient__full_name", "patient__medical_number", "chief_complaint")
    readonly_fields = ("arrived_at", "created_at", "updated_at")
