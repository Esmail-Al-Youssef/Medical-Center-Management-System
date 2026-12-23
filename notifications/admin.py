from django.contrib import admin

from .models import AppointmentReminder


@admin.register(AppointmentReminder)
class AppointmentReminderAdmin(admin.ModelAdmin):
    """سجل التذكيرات للقراءة فقط."""

    list_display = ("appointment", "kind", "status", "phone", "attempts", "created_at")
    list_filter = ("status", "kind")
    search_fields = ("phone", "error")
    readonly_fields = [f.name for f in AppointmentReminder._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
