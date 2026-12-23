#!/usr/bin/env python
"""Django's command-line utility for administrative tasks.

نقطة الدخول الرئيسية لمشروع نظام إدارة المركز الطبي متعدد التخصصات.
يستخدم متغير البيئة DJANGO_SETTINGS_MODULE لتحديد بيئة التشغيل
(development أو production)، ويُقرأ هذا المتغير من ملف .env عبر
python-dotenv قبل استدعاء Django (التفاصيل الكاملة في config/settings،
التي تُكتب في الدورة القادمة).
"""
import gettext
import os
import sys
from pathlib import Path


def main():
    """Run administrative tasks."""
    translate = gettext.translation(
        "django", localedir=Path(__file__).resolve().parent / "locale",
        languages=["en"], fallback=True,
    ).gettext
    # القيمة الافتراضية 'config.settings.development' تُستخدم فقط إذا لم
    # يُحدَّد DJANGO_SETTINGS_MODULE صراحة في البيئة (مثلاً عبر .env أو
    # متغيرات نظام التشغيل). في بيئة الإنتاج يجب تحديد
    # config.settings.production صراحة، ولا يُعتمد على القيمة الافتراضية هنا.
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            translate("تعذّر استيراد Django. تأكد من تثبيته وتفعيله ضمن "
            "البيئة الافتراضية (virtualenv)، وأنه متاح في PYTHONPATH. "
            "راجع requirements.txt وREADME.md لتعليمات التثبيت الكاملة.")
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
