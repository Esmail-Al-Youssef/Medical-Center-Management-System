"""حماية ملكية المريض: known_branches (متابعة داخل المستشفى) لا تعبر حدود المستشفى أبداً.
المشاركة بين المستشفيات تتم حصراً عبر السجل الموحّد (unified_record) بموافقة وتدقيق، لا عبر هذه العلاقة."""
from django.core.exceptions import ValidationError
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from core.models import Branch

from .models import Patient

MSG = "لا يمكن ضمّ مريض إلى فرع تابع لمستشفى آخر؛ المشاركة بين المستشفيات عبر السجل الموحّد بموافقة فقط."


@receiver(m2m_changed, sender=Patient.known_branches.through, dispatch_uid="patients_known_branches_same_hospital")
def known_branches_same_hospital(sender, instance, action, reverse, pk_set, **kwargs):
    if action != "pre_add" or not pk_set:
        return
    if reverse:  # branch.known_patients.add(patient...)
        patients = Patient._base_manager.filter(pk__in=pk_set)
        if patients.exclude(hospital_id=instance.hospital_id).exists() or patients.filter(hospital__isnull=True).exists():
            raise ValidationError(MSG)
    else:
        if instance.hospital_id is None:
            raise ValidationError(MSG)
        if Branch.objects.filter(pk__in=pk_set).exclude(hospital_id=instance.hospital_id).exists():
            raise ValidationError(MSG)
