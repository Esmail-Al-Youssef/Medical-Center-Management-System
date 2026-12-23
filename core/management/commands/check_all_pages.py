"""
أمر إدارة: يفحص كل مسارات الموقع (GET) بعد تسجيل دخول تلقائي بحساب
تزوّده أنت، ويطبع تقريراً بأي مسار رجّع خطأ (500) أو استجابة غير
متوقعة. يشتغل مباشرة عبر Django Test Client محلياً (بدون الحاجة
لرابط Cloudflare أو أي اتصال خارجي)، فهو أسرع وأدق من تصفح كل صفحة
يدوياً.

الاستخدام:
    venv\\Scripts\\python.exe manage.py check_all_pages --username YOUR_USER --password YOUR_PASS

ملاحظة: شغّله بحساب admin (superuser) حتى يقدر يوصل لأكبر عدد ممكن
من الصفحات (صفحات الإدارة، العيادات، إلخ).
"""

import re

from django.core.management.base import BaseCommand, CommandError
from django.test import Client
from django.urls import get_resolver
from django.urls.resolvers import URLPattern, URLResolver

IGNORED_PREFIXES = ("admin/", "static/", "media/")

CONVERTER_SAMPLES = [
    (re.compile(r"<int:[^>]+>"), "1"),
    (re.compile(r"<slug:[^>]+>"), "test-slug"),
    (re.compile(r"<uuid:[^>]+>"), "00000000-0000-0000-0000-000000000000"),
    (re.compile(r"<str:[^>]+>"), "test"),
    (re.compile(r"<path:[^>]+>"), "test"),
]


def iter_patterns(resolver, prefix=""):
    for p in resolver.url_patterns:
        if isinstance(p, URLResolver):
            yield from iter_patterns(p, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern)


class Command(BaseCommand):
    help = "يفحص كل مسارات الموقع (GET) بعد تسجيل الدخول، ويبلغ عن أي صفحة ترجع خطأ 500."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True, help="اسم مستخدم للدخول (يفضّل admin)")
        parser.add_argument("--password", required=True, help="كلمة مرور هذا المستخدم")

    def handle(self, *args, **options):
        client = Client()
        logged_in = client.login(username=options["username"], password=options["password"])
        if not logged_in:
            raise CommandError("فشل تسجيل الدخول — تأكد من اسم المستخدم وكلمة المرور.")

        resolver = get_resolver()
        seen = set()
        results = []

        for raw_pattern in iter_patterns(resolver):
            if raw_pattern.startswith(IGNORED_PREFIXES):
                continue

            path = raw_pattern
            for regex, sample in CONVERTER_SAMPLES:
                path = regex.sub(sample, path)

            if "<" in path:
                continue

            url = "/" + path
            if url in seen:
                continue
            seen.add(url)

            try:
                response = client.get(url, follow=True)
                status = response.status_code
                note = ""
                if status == 500:
                    content = response.content.decode(errors="ignore")
                    m = re.search(r"Exception Value:</th>\s*<td>(.*?)</td>", content, re.S)
                    if not m:
                        m = re.search(r"<pre class=\"exception_value\">(.*?)</pre>", content, re.S)
                    note = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else "500 بدون تفاصيل واضحة بالمحتوى"
            except Exception as e:  # noqa: BLE001
                status = "EXC"
                note = f"{type(e).__name__}: {e}"

            results.append((url, status, note))

        self.stdout.write(self.style.MIGRATE_HEADING(f"\nتم فحص {len(results)} مساراً:\n"))

        ok_statuses = (200, 301, 302, 403, 405)
        problems = []

        for url, status, note in sorted(results, key=lambda r: str(r[1]), reverse=True):
            if status in ok_statuses:
                marker = self.style.SUCCESS("OK ")
            elif status == 404:
                marker = self.style.WARNING("404")
            else:
                marker = self.style.ERROR("!! ")
                problems.append((url, status, note))
            line = f"[{marker}] {status!s:>4}  {url}"
            if note:
                line += f"   — {note}"
            self.stdout.write(line)

        self.stdout.write("\n" + ("=" * 60))
        if problems:
            self.stdout.write(self.style.ERROR(f"عدد المسارات التي فيها مشاكل حقيقية (500/استثناء): {len(problems)}"))
            for url, status, note in problems:
                self.stdout.write(self.style.ERROR(f"  - {url} ({status}): {note}"))
        else:
            self.stdout.write(self.style.SUCCESS("ما في أي صفحة رجّعت خطأ 500 أو استثناء. 🎉"))
        self.stdout.write(
            "\nملاحظة: 404 لمسارات فيها رقم (pk=1) وهمي أمر طبيعي إذا السجل رقم 1 "
            "مو موجود فعلاً بقاعدة بياناتك — المهم غياب 500/الاستثناءات."
        )
