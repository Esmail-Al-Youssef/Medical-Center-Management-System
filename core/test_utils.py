"""أدوات اختبار مستقلة عن بيانات البيئة: تنشئ مستشفى وفرعاً رئيسياً بأسماء فريدة، فلا اعتماد على اسم ثابت."""
import itertools

from core.models import Branch, Hospital

_counter = itertools.count(1)


def make_hospital(prefix="مستشفى اختبار", branches=1):
    """يعيد (مستشفى، فرع رئيسي)؛ الفروع الإضافية متاحة عبر Branch.objects.filter(hospital=h)."""
    n = next(_counter)
    hospital = Hospital.objects.create(name=f"{prefix} {n}")
    main = Branch.objects.create(name=f"الرئيسي {n}", hospital=hospital, is_main=True)
    for i in range(1, branches):
        Branch.objects.create(name=f"فرع {n}-{i}", hospital=hospital)
    return hospital, main
