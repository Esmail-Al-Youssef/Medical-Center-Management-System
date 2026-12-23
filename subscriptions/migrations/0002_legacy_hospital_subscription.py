from django.db import migrations


class Migration(migrations.Migration):
    """كانت تمنح كل مستشفى قائم 90 يوماً مجانية (افتراض غير معتمد). أُلغي هذا السلوك: لا منح تلقائي.
    المعالجة الآمنة للمستشفيات القائمة في 0004 (حالة «بحاجة لمراجعة المالك»). تُبقى الهجرة فارغة كي لا يتعارض تاريخ قواعد بيانات طُبِّقت عليها."""

    dependencies = [("subscriptions", "0001_initial")]
    operations = []
