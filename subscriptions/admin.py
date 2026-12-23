from django.contrib import admin

from .models import Plan, PlanPrice, Subscription, SubscriptionEvent, SubscriptionPayment


class PlanPriceInline(admin.TabularInline):
    model = PlanPrice
    extra = 0


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "period", "is_active")
    inlines = [PlanPriceInline]


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("hospital", "plan", "paid_until", "suspended")
    readonly_fields = ("trial_started_at",)


@admin.register(SubscriptionPayment)
class SubscriptionPaymentAdmin(admin.ModelAdmin):
    list_display = ("subscription", "amount", "currency", "status", "created_at")
    readonly_fields = ("status", "decided_by", "decided_at", "extended_to")  # التأكيد عبر لوحة المالك فقط

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionEvent)
class SubscriptionEventAdmin(admin.ModelAdmin):
    list_display = ("hospital", "event", "actor", "at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
