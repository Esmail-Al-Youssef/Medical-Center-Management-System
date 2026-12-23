from django.contrib import admin

from .models import HospitalMembership


@admin.register(HospitalMembership)
class HospitalMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "hospital", "role")
    list_filter = ("hospital", "role")
    search_fields = ("user__username",)
