"""
WSGI config لمشروع نظام إدارة المركز الطبي.

يُستخدم هذا الملف من قِبل خوادم WSGI مثل gunicorn في بيئة الإنتاج
(راجع requirements.txt وقاعدة الأمان: عدم استخدام 'manage.py runserver'
في الإنتاج). القيمة الافتراضية لـ DJANGO_SETTINGS_MODULE هنا هي
'config.settings.production' تحديداً (بخلاف manage.py الذي يفترض
development افتراضياً)، لأن هذا الملف مخصص لمسار تشغيل الإنتاج.
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
