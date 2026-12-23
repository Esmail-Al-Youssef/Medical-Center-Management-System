from django.contrib import admin, messages

from .models import ApiKey, WebhookDelivery, WebhookEndpoint, SCOPES
from .webhooks import validate_url


@admin.register(ApiKey)
class ApiKeyAdmin(admin.ModelAdmin):
    list_display = ("name", "prefix", "scopes", "is_active", "last_used_at")
    fields = ("name", "scopes", "is_active")
    readonly_fields = ()

    def save_model(self, request, obj, form, change):
        if change:
            super().save_model(request, obj, form, change)
            return
        scopes = [s.strip() for s in obj.scopes.split(",") if s.strip()]
        unknown = [s for s in scopes if s not in SCOPES]
        if unknown:
            messages.error(request, f"صلاحيات غير معروفة: {', '.join(unknown)} — استُبدلت بـ appointments:read")
            scopes = ["appointments:read"]
        created, raw = ApiKey.issue(name=obj.name, scopes=",".join(scopes), created_by=request.user)
        obj.pk, obj.prefix, obj.key_hash, obj.scopes, obj.created_by = created.pk, created.prefix, created.key_hash, created.scopes, request.user
        obj._state.adding = False
        messages.warning(request, f"احفظ المفتاح الآن، لن يُعرض مرة أخرى: {raw}")


@admin.register(WebhookEndpoint)
class WebhookEndpointAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "is_active")

    def save_model(self, request, obj, form, change):
        error = validate_url(obj.url)
        if error:
            messages.error(request, f"تحذير: {error}. لن تُرسل التسليمات حتى يُصحَّح.")
        super().save_model(request, obj, form, change)


@admin.register(WebhookDelivery)
class WebhookDeliveryAdmin(admin.ModelAdmin):
    list_display = ("id", "endpoint", "event", "status", "attempts", "created_at")
    list_filter = ("status", "event")
    readonly_fields = [f.name for f in WebhookDelivery._meta.fields]

    def has_add_permission(self, request):
        return False
