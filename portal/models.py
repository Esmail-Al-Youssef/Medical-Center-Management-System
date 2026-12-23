from django.conf import settings
from django.db import models


class PortalActivationCode(models.Model):
    """رمز تفعيل لمرة واحدة يُسلَّم للمريض من الاستقبال ليفعّل حسابه في بوابة المريض. يُخزَّن مجزَّأً فقط."""

    patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="activation_codes")
    code_hash = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
