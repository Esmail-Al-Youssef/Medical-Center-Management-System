"""يحمّل قائمة مرجعية أولية بتداخلات دوائية شائعة (بالأسماء العلمية). يراجعها الصيدلي المسؤول ويوسّعها من لوحة الإدارة.

python manage.py load_interactions        # يضيف الناقص فقط ولا يعدّل ما عدّله الصيدلي
"""
from django.core.management.base import BaseCommand

from pharmacy.models import DrugInteraction

M, D, L = "MAJOR", "MODERATE", "MINOR"
PAIRS = [
    ("warfarin", "aspirin", M, "ازدياد خطر النزف. تجنّب الجمع إلا بإشراف."),
    ("warfarin", "ibuprofen", M, "ازدياد خطر النزف الهضمي. يُفضَّل بديل."),
    ("warfarin", "diclofenac", M, "ازدياد خطر النزف الهضمي. يُفضَّل بديل."),
    ("warfarin", "metronidazole", M, "يرفع تأثير الوارفارين وخطر النزف؛ راقب INR."),
    ("warfarin", "ciprofloxacin", D, "قد يرفع INR؛ راقب."),
    ("sildenafil", "nitroglycerin", M, "هبوط ضغط شديد؛ ممنوع الجمع."),
    ("simvastatin", "clarithromycin", M, "خطر انحلال الربيدات؛ تجنّب الجمع."),
    ("atorvastatin", "clarithromycin", M, "خطر انحلال الربيدات؛ تجنّب الجمع أو عدّل الجرعة."),
    ("aspirin", "ibuprofen", D, "قد يقلل الأثر المضاد للصفيحات ويزيد خطر نزف المعدة."),
    ("lisinopril", "spironolactone", M, "خطر فرط بوتاسيوم الدم؛ راقب البوتاسيوم والكرياتينين."),
    ("enalapril", "spironolactone", M, "خطر فرط بوتاسيوم الدم؛ راقب البوتاسيوم والكرياتينين."),
    ("methotrexate", "trimethoprim", M, "سمّية نقوية شديدة؛ تجنّب الجمع."),
    ("methotrexate", "ibuprofen", M, "يرفع سمّية الميثوتركسات؛ تجنّب أو راقب."),
    ("ciprofloxacin", "theophylline", M, "ارتفاع مستوى الثيوفيلين وخطر اختلاج."),
    ("digoxin", "amiodarone", M, "ارتفاع مستوى الديجوكسين؛ خفّض الجرعة وراقب."),
    ("digoxin", "clarithromycin", M, "ارتفاع مستوى الديجوكسين وسمّيته."),
    ("tramadol", "fluoxetine", M, "خطر متلازمة السيروتونين واختلاج."),
    ("tramadol", "sertraline", M, "خطر متلازمة السيروتونين واختلاج."),
    ("sertraline", "ibuprofen", D, "ازدياد خطر النزف الهضمي."),
    ("clopidogrel", "omeprazole", D, "قد ينقص فعالية الكلوبيدوغريل؛ فضّل بانتوبرازول."),
    ("metformin", "furosemide", L, "قد يتغير مستوى الميتفورمين؛ راقب الوظيفة الكلوية."),
    ("potassium chloride", "spironolactone", M, "خطر فرط بوتاسيوم الدم."),
    ("amlodipine", "simvastatin", D, "لا تتجاوز سيمفاستاتين 20 ملغ يومياً مع الأملوديبين."),
]


class Command(BaseCommand):
    help = "Load a starter reference list of common drug interactions."

    def handle(self, *args, **options):
        created = 0
        for a, b, severity, note in PAIRS:
            x, y = sorted([a, b])
            _obj, was_created = DrugInteraction.objects.get_or_create(drug_a=x, drug_b=y, defaults={"severity": severity, "note": note})
            created += was_created
        self.stdout.write(f"{created} interaction(s) added, {len(PAIRS) - created} already present.")
