"""Secure Django Admin integration for the custom medical-center user model."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.core.exceptions import ValidationError

from .forms import StaffCreationForm
from .models import PasswordAdminEvent, User, UserRole


def _may_assign_application_admin(user):
    """Application ADMIN is separate from Django's is_staff/is_superuser flags."""
    return bool(getattr(user, "is_superuser", False) or getattr(user, "role", None) == UserRole.ADMIN)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    """Preserve Django's password handling while guarding privilege escalation."""

    add_form = StaffCreationForm
    list_display = DjangoUserAdmin.list_display + ("role", "phone_number")
    list_filter = DjangoUserAdmin.list_filter + ("role",)
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("معلومات إضافية خاصة بالمركز الطبي", {"fields": ("role", "phone_number", "must_change_password")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("username", "password1", "password2")}),) + (
        ("المعلومات الشخصية", {"fields": ("first_name", "last_name", "email")}),
        ("معلومات إضافية خاصة بالمركز الطبي", {"fields": ("role", "phone_number", "must_change_password")}),
    )

    def get_form(self, request, obj=None, **kwargs):
        base_form = super().get_form(request, obj, **kwargs)
        actor = request.user
        can_assign_admin = _may_assign_application_admin(actor)

        class RequestBoundUserForm(base_form):
            def __init__(self, *args, **form_kwargs):
                super().__init__(*args, **form_kwargs)
                self.actor = actor
                if "role" in self.fields and not can_assign_admin:
                    self.fields["role"].choices = tuple(
                        choice for choice in self.fields["role"].choices
                        if choice[0] != UserRole.ADMIN
                    )

            def clean(self):
                cleaned = super().clean()
                if cleaned.get("role") == UserRole.ADMIN and not can_assign_admin:
                    self.add_error("role", ValidationError(
                        "لا تملك صلاحية إنشاء أو منح دور مدير النظام."
                    ))
                return cleaned

        return RequestBoundUserForm

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if request.user.is_superuser:
            return fieldsets

        # Non-superuser staff can manage ordinary account data, but cannot
        # grant Django permissions, staff access, or superuser status.
        restricted = {"is_staff", "is_superuser", "groups", "user_permissions"}
        safe_fieldsets = []
        for title, options in fieldsets:
            fields = options.get("fields", ())
            filtered = tuple(name for name in fields if name not in restricted)
            if filtered:
                safe_fieldsets.append((title, {**options, "fields": filtered}))
        return tuple(safe_fieldsets)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.role == UserRole.ADMIN and not _may_assign_application_admin(request.user):
            return False
        return super().has_change_permission(request, obj)


@admin.register(PasswordAdminEvent)
class PasswordAdminEventAdmin(admin.ModelAdmin):
    """عرض فقط: سجل إجراءات كلمات المرور لا يُعدَّل ولا يُحذف من الواجهة."""

    list_display = ("created_at", "action", "actor_username", "target_username", "ip_address")
    list_filter = ("action",)
    search_fields = ("actor_username", "target_username")
    readonly_fields = [field.name for field in PasswordAdminEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
