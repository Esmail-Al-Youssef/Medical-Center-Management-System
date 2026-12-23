# حزمة إعدادات Django مقسّمة إلى ملفات مستقلة حسب البيئة:
#   base.py         — الإعدادات المشتركة بين جميع البيئات.
#   development.py  — إعدادات التطوير المحلي، مع تخصيصات DEBUG.
#   production.py   — إعدادات الإنتاج، مع ضوابط DEBUG وALLOWED_HOSTS والأمان.
#   local_waitress.py — يرث production ويعطّل HTTPS فقط لمستمع 127.0.0.1:8000 المحلي.
#   tunnel.py       — اسم قديم للتوافق؛ يحيل إلى production.
#
# يُترك هذا الملف دون إعدادات تنفيذية؛ ويُحدَّد ملف الإعدادات المطلوب
# عبر متغير البيئة DJANGO_SETTINGS_MODULE (مثل config.settings.development).
