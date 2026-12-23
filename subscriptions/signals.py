from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from core.models import Hospital

from .guard import GUARDED_LABELS, block_write
from .models import Subscription


@receiver(post_save, sender=Hospital, dispatch_uid="subscriptions_start_trial")
def start_trial_for_new_hospital(sender, instance, created, raw=False, **kwargs):
    """مستشفى جديد: اشتراك بتجربة 14 يوماً (مرة واحدة لكل مستشفى)."""
    if raw or not created:
        return
    sub, made = Subscription.objects.get_or_create(hospital=instance)
    if made:
        sub.start_trial()


for _label in GUARDED_LABELS:
    pre_save.connect(block_write, sender=_label, weak=False, dispatch_uid="mc-ro-save-" + _label)
    pre_delete.connect(block_write, sender=_label, weak=False, dispatch_uid="mc-ro-del-" + _label)
