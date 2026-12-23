from django.db import migrations

# جداول إعدادات تُنشأ آلياً لأي فرع (هوية المركز وصلاحيات الوحدات)؛ لا تُعدّ «بيانات» عند فحص فرع نائب.
_CONFIG_MODELS = {"clinicprofile", "rolemoduleaccess"}


def _reference_count(branch, ignore_config=False):
    total = 0
    for rel in branch._meta.related_objects:
        accessor = rel.get_accessor_name()
        if accessor is None:
            continue
        if ignore_config and rel.related_model._meta.model_name in _CONFIG_MODELS:
            continue
        try:
            total += getattr(branch, accessor).count()
        except Exception:  # علاقة لا تُحسب بسهولة: نعتبرها مستخدمة (أمان)
            total += 1
    return total


def _created_by_migration_0003(apps, branch, branches_qs):
    """دليل موثوق: أقدم فرع (أصغر pk)، أُنشئ خلال 120 ثانية من لحظة تطبيق الهجرة core.0003_branch فعلياً
    (سجل django_migrations)، ولا يُشار إليه من أي سجل. الاسم وحده ليس دليلاً."""
    from datetime import timedelta

    from django.db.migrations.recorder import MigrationRecorder

    applied = (
        MigrationRecorder.Migration.objects.filter(app="core", name="0003_branch").values_list("applied", flat=True).first()
    )
    created = getattr(branch, "created_at", None)
    if applied is None or created is None:
        return False
    if branches_qs.order_by("pk").values_list("pk", flat=True).first() != branch.pk:
        return False
    return abs(created - applied) <= timedelta(seconds=120)


def _database_is_pristine(apps):
    """قاعدة جديدة فعلاً: لا مستخدمين ولا مرضى إطلاقاً (أي قاعدة قديمة فيها مستخدم واحد على الأقل فتُعدّ غير جديدة)."""
    return not apps.get_model("accounts", "User").objects.exists() and not apps.get_model("patients", "Patient").objects.exists()


def resolve(apps, schema_editor):
    """قبل فرض NOT NULL: لا يُحذف أي فرع اعتماداً على اسمه. يُحذف فقط الفرع النائب الذي يثبت (بسجل الهجرات وزمن الإنشاء
    وأقدمية المفتاح) أنه من إنشاء الهجرة 0003 ولا يُشار إليه من أي سجل. غير ذلك: تتوقف الهجرة وتعرض الفرع للمراجعة
    ولا تُحذف بيانات ولا تُغيَّر ملكية بالتخمين."""
    Branch = apps.get_model("core", "Branch")
    all_branches = Branch.objects.all()
    unresolved = []
    for branch in Branch.objects.filter(hospital__isnull=True):
        placeholder = _created_by_migration_0003(apps, branch, all_branches)
        if placeholder and _reference_count(branch) == 0:
            branch.delete()
        elif placeholder and _reference_count(branch, ignore_config=True) == 0 and _database_is_pristine(apps):
            # قاعدة جديدة: الفرع النائب لا يشير إليه سوى إعدادات افتراضية مُولَّدة آلياً (تُحذف معه بالتتالي)؛
            # لا مستخدمين ولا مرضى ولا بيانات، فلا ضياع لشيء. غير ذلك يبقى الإيقاف والمراجعة.
            branch.delete()
        else:
            unresolved.append(f"{branch.pk}:{branch.name}")
    if unresolved:
        raise RuntimeError(
            "توجد فروع بلا مستشفى تحتاج مراجعة (" + "، ".join(unresolved) + "). لن تُخمَّن ملكيتها ولن تُحذف. "
            "حدّد مستشفاها صراحةً: شغّل  python manage.py assign_legacy_hospital --name \"اسم المستشفى\" "
            "[--governorate CODE]  ثم أعد المحاولة. راجع أيضاً: python manage.py hospital_preflight_report"
        )


class Migration(migrations.Migration):

    dependencies = [("core", "0012_main_branch_per_hospital")]

    operations = [migrations.RunPython(resolve, migrations.RunPython.noop)]
