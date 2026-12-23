"""
الإعدادات الأساسية المشتركة بين كل بيئات التشغيل (development وproduction).

لا توضع هنا أي قيم حساسة (SECRET_KEY، كلمة مرور قاعدة البيانات، إلخ)؛
تُقرأ جميعها من متغيرات البيئة عبر python-dotenv، وفق قاعدة الأمان
المعتمدة في docs/ARCHITECTURE.md: "لا يُوضع SECRET_KEY الحقيقي
داخل المستودع، ولا تُضمَّن كلمات مرور PostgreSQL في ملفات المشروع".

development.py وproduction.py يستوردان كل شيء من هذا الملف
(`from .base import *`) ثم يُخصِّصان القيم التي تختلف بين البيئتين
(DEBUG، ALLOWED_HOSTS، إلخ) — تُكتب في الدورة القادمة.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# جذر المشروع: .../medical_center_project/
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# تحميل متغيرات البيئة من ملف .env في جذر المشروع (إن وُجد).
# في الإنتاج، يمكن الاعتماد بدلاً من ذلك على متغيرات بيئة النظام
# مباشرة (مثلاً عبر systemd أو منصة الاستضافة)، وهذا السطر لا يضر
# في تلك الحالة لأن load_dotenv لا تفعل شيئاً إذا لم يوجد الملف.
load_dotenv(BASE_DIR / ".env")

# ============================================================
# SECRET_KEY — يُقرأ إلزامياً من متغير بيئة؛ لا قيمة افتراضية آمنة هنا.
# إذا لم يُحدَّد SECRET_KEY في البيئة، يفشل التشغيل فوراً بخطأ واضح
# بدل الاعتماد على قيمة افتراضية مكشوفة في الكود (وهذا مقصود لأسباب أمنية).
# ============================================================
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "متغير البيئة DJANGO_SECRET_KEY غير معرَّف. "
        "أنشئ ملف .env بالاعتماد على .env.example وحدد قيمة سرية عشوائية. "
        "لا تشغّل المشروع أبداً بقيمة افتراضية ثابتة لهذا المتغير."
    )

# ============================================================
# التطبيقات المثبتة
# ============================================================
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # ضرورية فعلياً (وليست اختيارية) لأن appointments/models.py (الدورة 35)
    # يستخدم django.contrib.postgres.constraints.ExclusionConstraint
    # وdjango.contrib.postgres.fields.DateTimeRangeField؛ بدون هذا
    # التطبيق في INSTALLED_APPS، تفشل migrations هذا التطبيق فعلياً عند
    # محاولة تشغيلها. يتطلب أيضاً قاعدة بيانات PostgreSQL فعلية (وليس
    # SQLite)، وهو متوافق مع القرار المعتمد أصلاً في docs/ARCHITECTURE.md
    # بأن PostgreSQL هي قاعدة البيانات المستهدفة للتشغيل.
    "django.contrib.postgres",
]

LOCAL_APPS = [
    "core",
    "accounts",
    "tenancy",
    "subscriptions",
    "unified_record",
    "platform_console",
    "departments",
    "patients",
    "appointments",
    "medical_records",
    "referrals",
    "followups",
    "billing",
    "accounting",
    "notifications",
    "portal",
    "integrations",
    "laboratory",
    "pharmacy",
    "radiology",
    "reception",
    "dashboard",
]

INSTALLED_APPS = DJANGO_APPS + LOCAL_APPS

# ============================================================
# Middleware (الترتيب القياسي الموصى به من Django، مع إضافات لاحقة
# عند الحاجة فقط — لا إضافات غير مبررة الآن)
# ============================================================
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "core.middleware.ArabicDefaultLanguageMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # العربية افتراضياً؛ والإنجليزية فقط عند اختيارها صراحة عبر الكوكي
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "accounts.middleware.IdleTimeoutMiddleware",  # إنهاء الجلسة بعد خمول (MCMS_IDLE_TIMEOUT_MINUTES)
    "accounts.middleware.TwoFactorMiddleware",  # التحقق بخطوتين (اختياري؛ MCMS_REQUIRE_2FA_ROLES لفرضه)
    "accounts.middleware.MustChangePasswordMiddleware",  # يفرض تغيير كلمة المرور عند طلب المدير
    "core.middleware.BranchMiddleware",  # الفرع النشط (تعدد الفروع)
    "core.middleware.RlsContextMiddleware",  # سياق RLS لكل معاملة (يعمل فقط عند MCMS_RLS_ENABLED)
    "subscriptions.middleware.SubscriptionMiddleware",  # قراءة فقط عند انتهاء الاشتراك
    "core.middleware.BranchManagerScopeMiddleware",
    "core.middleware.ModuleAccessMiddleware",  # صلاحيات الوحدات المخصصة لكل دور (منع)
    "core.middleware.PlatformOwnerScopeMiddleware",  # مالك المنصة: لا وصول سريري تلقائي
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.security.SecurityHeadersMiddleware",  # CSP + Permissions-Policy + no-store للصفحات الخاصة
]

ROOT_URLCONF = "config.urls"
TEST_RUNNER = "core.test_runner.MedicalDiscoverRunner"

# ترويسة CSP: enforce | report-only | off
MCMS_CSP_MODE = os.environ.get("MCMS_CSP_MODE", "enforce").strip().lower()
# مسار لوحة Django الإدارية (غيّره في الإنتاج لتقليل المسح الآلي، مثال: ops-7f3k/)
# وضع التوافق مع النشر القديم أحادي المستشفى (مُعطَّل افتراضياً = Fail Closed). ممنوع في الإنتاج (انظر production.py).
MCMS_LEGACY_COMPAT = os.environ.get("MCMS_LEGACY_COMPAT", "0").strip().lower() in ("1", "true", "yes")
def _env_int(name, default):
    try:
        raw = os.environ.get(name)
        if raw is None or raw.strip() == "":
            return default
        return int(raw)
    except (TypeError, ValueError):
        return default


# سياسات غير معتمدة بعد: المشاركة بين المستشفيات معطّلة افتراضياً، والقيم أدناه مقترحة وقابلة للتهيئة (docs/PENDING_DECISIONS.md).
MCMS_UNIFIED_RECORD_SHARING_ENABLED = os.environ.get("MCMS_UNIFIED_RECORD_SHARING_ENABLED", "0").strip().lower() in ("1", "true", "yes")
MCMS_CONSENT_MAX_DAYS = _env_int("MCMS_CONSENT_MAX_DAYS", 365)
MCMS_BREAK_GLASS_MIN_REASON = _env_int("MCMS_BREAK_GLASS_MIN_REASON", 15)
MCMS_BREAK_GLASS_HOURS = _env_int("MCMS_BREAK_GLASS_HOURS", 2)
# مدة الباقة غير معتمدة تجارياً: بلا قيمة افتراضية. بدونها يُدخل المالك عدد الأيام عند كل تأكيد دفعة (وإلا يُرفض التأكيد).
MCMS_PLAN_DAYS_MONTHLY = _env_int("MCMS_PLAN_DAYS_MONTHLY", None)
MCMS_PLAN_DAYS_YEARLY = _env_int("MCMS_PLAN_DAYS_YEARLY", None)
# مالك المنصة لا يصل للصفحات السريرية تلقائياً (يُعطَّل فقط عبر وضع التوافق القديم).
MCMS_ADMIN_URL = os.environ.get("MCMS_ADMIN_URL", "admin/").strip().lstrip("/")
if not MCMS_ADMIN_URL.endswith("/"):
    MCMS_ADMIN_URL += "/"

# كاش مشترك بين عمال gunicorn (حدّ المحاولات، منع إعادة استخدام رموز 2FA). الجدول: python manage.py createcachetable
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "mcms_cache",
    }
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "core.context_processors.navigation_context",
                "core.context_processors.clinic_profile",
                "core.context_processors.module_access",
                "core.context_processors.branch_context",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ============================================================
# نموذج المستخدم المخصص (قرار معماري من الدورة 3 — يجب أن يسبق
# أي migration أساسي؛ accounts.User سيُكتب في الدورة التالية ضمن
# المرحلة 3 حسب docs/ARCHITECTURE.md)
# ============================================================
AUTH_USER_MODEL = "accounts.User"

# ============================================================
# قاعدة البيانات — PostgreSQL هي القاعدة المستهدفة للتشغيل الفعلي
# (وفق docs/ARCHITECTURE.md). تُقرأ كل القيم من متغيرات بيئة؛
# لا توجد قيمة افتراضية لكلمة المرور لأي سبب أمني.
# ============================================================
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "medical_center_db"),
        "USER": os.environ.get("DB_USER", "medical_center_user"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}

# ============================================================
# التحقق من كلمات المرور (إعدادات Django القياسية الآمنة)
# ============================================================
AUTH_PASSWORD_VALIDATORS = [
    # مغلّفات عربية للمدققات القياسية (نفس الشروط، رسائل مترجمة من كتالوج المشروع): core/password_validators.py
    {"NAME": "core.password_validators.ArabicUserAttributeSimilarityValidator"},
    {"NAME": "core.password_validators.ArabicMinimumLengthValidator", "OPTIONS": {"min_length": 9}},
    {"NAME": "core.password_validators.ArabicCommonPasswordValidator"},
    {"NAME": "core.password_validators.ArabicNumericPasswordValidator"},
]

# ============================================================
# اللغة والمنطقة الزمنية — دعم العربية RTL والإنجليزية LTR
# ============================================================
LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "Asia/Damascus")
USE_I18N = True
USE_TZ = True

# ============================================================
# الملفات الثابتة والوسائط
# ============================================================
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # يُستخدم مع collectstatic في الإنتاج فقط

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Private radiology uploads are rejected unless a reachable ClamAV daemon is
# configured. Never silently disable malware scanning in production.
RADIOLOGY_CLAMAV_HOST = os.environ.get("RADIOLOGY_CLAMAV_HOST", "")
RADIOLOGY_CLAMAV_PORT = int(os.environ.get("RADIOLOGY_CLAMAV_PORT", "3310"))
RADIOLOGY_CLAMAV_TIMEOUT = float(os.environ.get("RADIOLOGY_CLAMAV_TIMEOUT", "10"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ============================================================
# إعدادات الجلسات وتسجيل الخروج (قاعدة أمان: حماية الجلسات)
# ============================================================
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 ساعات — مناسب لدوام موظفي مركز طبي
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
MCMS_IDLE_TIMEOUT_MINUTES = int(os.environ.get("MCMS_IDLE_TIMEOUT_MINUTES", "60"))  # 0 = تعطيل

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "accounts:login"

# أدوار يُفرض عليها التحقق بخطوتين، مفصولة بفواصل (مثال: ADMIN,ACCOUNTANT). فارغ = اختياري لكل مستخدم.
MCMS_REQUIRE_2FA_ROLES = [r.strip().upper() for r in os.environ.get("MCMS_REQUIRE_2FA_ROLES", "").split(",") if r.strip()]

# --- تذكير المواعيد (notifications/reminder_backends.py) ---
MCMS_REMINDER_BACKEND = os.environ.get("MCMS_REMINDER_BACKEND", "console")  # console | webhook
MCMS_REMINDER_WEBHOOK_URL = os.environ.get("MCMS_REMINDER_WEBHOOK_URL", "")
MCMS_REMINDER_WEBHOOK_TOKEN = os.environ.get("MCMS_REMINDER_WEBHOOK_TOKEN", "")
MCMS_REMINDER_LANGUAGE = os.environ.get("MCMS_REMINDER_LANGUAGE", "ar")
MCMS_EXPIRY_WARNING_DAYS = int(os.environ.get("MCMS_EXPIRY_WARNING_DAYS", "30"))


# الرسائل النصية (استعادة كلمة المرور وتفعيل حساب المريض). الافتراضي معطّل ويفشل بأمان.
SMS_BACKEND = os.environ.get("SMS_BACKEND", "disabled").strip().lower()  # disabled | http | console
SMS_API_URL = os.environ.get("SMS_API_URL", "").strip()
SMS_API_KEY = os.environ.get("SMS_API_KEY", "")
SMS_SENDER = os.environ.get("SMS_SENDER", "").strip()
SMS_FIELD_TO = os.environ.get("SMS_FIELD_TO", "to")
SMS_FIELD_TEXT = os.environ.get("SMS_FIELD_TEXT", "message")
SMS_FIELD_SENDER = os.environ.get("SMS_FIELD_SENDER", "sender")
SMS_ENABLED = (SMS_BACKEND == "http" and SMS_API_URL.lower().startswith("https://")) or SMS_BACKEND == "console"

# RLS اختياري (انظر docs/RLS_AND_DB_ISOLATION.md): لا تُفعَّل إلا بعد install_rls + rls_status بدور التطبيق.
MCMS_RLS_ENABLED = os.environ.get("MCMS_RLS_ENABLED", "0") == "1"
