from django.contrib import admin

from .models import Clinic, Doctor, Nurse, Specialty, Unavailability, WorkSchedule


@admin.register(Specialty)
class SpecialtyAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Clinic)
class ClinicAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "location")


class WorkScheduleInline(admin.TabularInline):
    """
    عرض جداول عمل الطبيب مباشرة ضمن صفحته في admin، بدل الحاجة
    للتنقل إلى شاشة منفصلة — يسهّل على مدير النظام مراجعة جدول طبيب
    كامل دفعة واحدة.
    """

    model = WorkSchedule
    extra = 1


class UnavailabilityInline(admin.TabularInline):
    model = Unavailability
    extra = 0


@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ("__str__", "license_number", "default_appointment_duration_minutes")
    search_fields = ("user__username", "user__first_name", "user__last_name", "license_number")
    filter_horizontal = ("specialties", "clinics")
    inlines = [WorkScheduleInline, UnavailabilityInline]


@admin.register(Nurse)
class NurseAdmin(admin.ModelAdmin):
    list_display = ("__str__",)
    search_fields = ("user__username", "user__first_name", "user__last_name")
    filter_horizontal = ("clinics",)


@admin.register(WorkSchedule)
class WorkScheduleAdmin(admin.ModelAdmin):
    """
    تسجيل مستقل بالإضافة إلى WorkScheduleInline أعلاه: يسمح بالبحث
    والتصفية عبر كل جداول العمل في النظام دفعة واحدة (مثلاً: كل من
    يعمل يوم الجمعة)، وليس فقط ضمن صفحة طبيب واحد.
    """

    list_display = ("doctor", "clinic", "weekday", "start_time", "end_time")
    list_filter = ("weekday", "clinic")


@admin.register(Unavailability)
class UnavailabilityAdmin(admin.ModelAdmin):
    list_display = ("doctor", "date_from", "date_to", "reason")
    list_filter = ("date_from",)
