from django.contrib import admin
from .models import RadiologyOrder

@admin.register(RadiologyOrder)
class RadiologyOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "patient", "modality", "status", "requested_by", "created_at")
    list_filter = ("modality", "status", "created_at")
    search_fields = ("patient__full_name", "patient__medical_number", "body_site")
    readonly_fields = ("created_at", "updated_at", "completed_at")
    # Uploads must pass through the malware-scanning service; Django Admin
    # ModelForms alone cannot enforce the ClamAV scan workflow.
    exclude = ("image_file",)
