# التشغيل والنشر

> لم تُنفَّذ هذه الخطوات كلها في بيئة إعداد الحزمة (لا PostgreSQL ولا Windows). اختبرها على بيئة منفصلة قبل الاعتماد عليها.

## 1) التشغيل المحلي على Windows (`run_all.bat`)
1. **محلي فقط**: Waitress على `127.0.0.1:8000` بإعدادات `config.settings.local_waitress` (إنتاج + WhiteNoise، دون تحويل HTTPS على loopback). الرابط لا يظهر قبل نجاح فحص HTTP.
2. **محلي + Cloudflare Quick Tunnel** (بيانات DEMO فقط): مستمع محلي على 8000، ومستمع إنتاجي منفصل على `127.0.0.1:8001` يوجّه إليه `cloudflared`. يشترط قائمة بريد مسموح وكتابة `DEMO`، ويستخدم `--allowed-mail` (رمز بريد قبل الوصول إلى Django). لا يُعرض الرابط إلا بعد جاهزية المستمعين وتسجيل اتصال النفق ونجاح فحص HTTPS الخارجي (ترويسة `CF-Ray`). الرابط مؤقت وليس استضافة إنتاجية.
3. **تجهيز وفحص فقط**: دون تشغيل خادم.

ما يفعله المشغّل: التحقق من Python 3.11+ و`psql`؛ إنشاء `venv` وتثبيت `requirements.txt` ثم `pip check`؛ إنشاء `.env` من `.env.example` عند غيابه فقط؛ إنشاء الدور/القاعدة إن لم يوجدا (دون `SUPERUSER/CREATEDB/BYPASSRLS`)؛ تثبيت `btree_gist`؛ `check` و`makemigrations --check --dry-run` و`migrate` والاختبارات على `test_<DB_NAME>`. لا يحذف قاعدة بيانات، ولا يغيّر كلمة مرور دور موجود إلا بعد كتابة `CHANGE اسم_الدور`. إن كانت خدمة PostgreSQL المحلية الوحيدة متوقفة يطلب موافقتك لتشغيلها. `DB_HOST` يجب أن يكون محلياً.

**cloudflared**: يُنزَّل تلقائياً (الإصدار `2026.11.0`) ويُتحقق من SHA-256 قبل التشغيل؛ عند فشل DNS يستخدم DoH. يتطلب إنترنت. السجلات في `.runtime\cloudflared.stderr.log`. تشغيل النفق مباشرة: `powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -EnableQuickTunnel`.

**IP في OTP**: يُقبل `CF-Connecting-IP` فقط إذا وصل الطلب إلى منفذ الأصل (8001 افتراضياً، `CLOUDFLARE_TRUSTED_ORIGIN_PORT`) و`REMOTE_ADDR` loopback. لا يُستخدم `X-Forwarded-For` أبداً.

## 2) الإنتاج
- `config.settings.production`: `DEBUG=False`، `ALLOWED_HOSTS` صريح دون wildcard، `CSRF_TRUSTED_ORIGINS` بـ HTTPS، كوكيز آمنة، `SECURE_SSL_REDIRECT`.
- Windows: Waitress. Linux/Docker: Gunicorn (`requirements-linux.txt`) خلف nginx (`deploy/nginx/`، ومعه `docker-compose.tls.yml` لـ TLS). لا تستخدم `runserver` علناً.
- migrations عملية إصدار منفصلة بعد نسخ احتياطي واستعادة تجريبية؛ راجع `migrate --plan` أولاً.
- لا تفتح منفذ PostgreSQL على الإنترنت.
- Docker: `docker-compose.yml` (db postgres:16, web, nginx, volumes للـ static/media). نسخ/استعادة: `scripts/linux/backup_docker.sh` و`restore_docker.sh`.

متغيرات `.env`: `DJANGO_SECRET_KEY, DJANGO_SETTINGS_MODULE, DJANGO_TIME_ZONE, DB_NAME/USER/PASSWORD/HOST/PORT, DJANGO_ALLOWED_HOSTS, DJANGO_CSRF_TRUSTED_ORIGINS, DJANGO_SECURE_SSL_REDIRECT, DJANGO_HSTS_SECONDS, SMS_*, GUNICORN_WORKERS/TIMEOUT, RADIOLOGY_CLAMAV_HOST/PORT/TIMEOUT`.

## 3) الرسائل النصية SMS (استعادة كلمة المرور وتفعيل حساب المريض)
- استعادة كلمة المرور للموظفين والمرضى تتم برمز من 6 أرقام يصل برسالة نصية إلى رقم هاتف الحساب (للموظف: حقل الهاتف في حسابه، وللمريض: هاتف ملفه). رقم الهاتف يجب ألا يتكرر بين حسابات الموظفين.
- التفعيل الذاتي للمريض: من `/portal/activate/sms/` برقمه الوطني/الطبي فيصله رمز على هاتف ملفه. رمز الاستقبال المطبوع يبقى متاحاً.
- لا يعمل بدون مزوّد رسائل: يفشل بأمان (لا رمز يُطبع في أي سجل). الضبط في `.env`:

```
SMS_BACKEND=http            # disabled | http | console (للتطوير فقط)
SMS_API_URL=https://...     # يجب أن يكون HTTPS
SMS_API_KEY=...             # يُرسل كـ Authorization: Bearer
SMS_SENDER=MyCenter
SMS_FIELD_TO=to             # أسماء حقول JSON حسب المزوّد
SMS_FIELD_TEXT=message
SMS_FIELD_SENDER=sender
```
- الواجهة عامة (JSON عبر POST). إن كان مزوّدك يتطلب صيغة مختلفة عدّل `core/sms.py` (دالة واحدة).
- الاختبارات: `manage.py test accounts portal`.

## 4) النسخ الاحتياطي والاستعادة (Windows)
```powershell
.\scripts\backup_postgres.ps1                       # ينشئ dump في backups\ ويتحقق من فهرسه
.\scripts\restore_postgres.ps1 -BackupFile .\backups\medical_center_db_YYYYMMDD_HHMMSS.dump -ConfirmRestore
```
- يلزم `pg_dump/pg_restore` في PATH. النسخ لا يشمل `media` فانسخه منفصلاً.
- الاستعادة لا تستخدم `--clean`، بمعاملة واحدة، وقاعدة الهدف يجب أن تكون **فارغة**. جرّبها على قاعدة اختبار منفصلة (مع `btree_gist`)، ثم `check` و`showmigrations` و`test` والتحقق من البيانات.
- سياسة مقترحة: يومية على وسيط مشفّر منفصل، أسبوعية خارج الجهاز، وصول للمدير التقني فقط، اختبار استعادة دوري موثّق.

## 5) المرفقات الطبية
`/media/` غير متاح للعامة (محجوب في Django وnginx). رفع الأشعة عبر `upload_radiology_attachment()`: امتداد + حجم + بصمة المحتوى (JPEG/PNG/PDF/DICOM) ثم فحص ClamAV عبر `INSTREAM`؛ غياب الخدمة يرفض الرفع. انشر `clamd` على شبكة خاصة واضبط `RADIOLOGY_CLAMAV_*` (غير مضمّنة في Compose).

## 6) بوابة القبول قبل أي استخدام جدّي
```
manage.py check → makemigrations --check --dry-run → migrate --plan → migrate → test
```
اختبر بحساب لكل دور: تسجيل المريض ومنع التكرار؛ منع تداخل المواعيد؛ الزيارة والتشخيص والمختبر والأشعة واعتماد النتائج؛ الوصفة والصرف ومنع المخزون السالب والصرف المكرر؛ الفاتورة والتحصيل ومنع الدفعة المكررة؛ محاولة فتح سجل مستخدم آخر بتغيير المعرّف (يجب الرفض)؛ مراجعة `AuditLog`.

## 7) استكشاف الأخطاء
| المشكلة | الحل |
|---|---|
| `python` غير معروف | أعد تثبيت Python مع Add to PATH وافتح Terminal جديداً |
| `psql.exe` غير موجود | أضف `bin` الخاص بـ PostgreSQL إلى PATH |
| فشل اتصال التطبيق | راجع الخدمة و`DB_*`؛ لا تغيّر كلمة مرور دور موجود تلقائياً (`reset_postgres_password.ps1` عند الحاجة) |
| `btree_gist` مفقود | `CREATE EXTENSION IF NOT EXISTS btree_gist;` بصلاحية مسؤول |
| فشل `migrate` | خذ نسخة احتياطية واقرأ الخطأ؛ لا تحذف القاعدة ولا migrations |
| فشل الاختبارات | راجع traceback وصلاحية `CREATEDB` |
| OTP لا يصل | App Password و2-Step و المنفذ 587 وTLS |
| فشل النفق | تأكد من الإنترنت وراجع سجل cloudflared |

## 8) حدود الاعتماد
نجاح الإعداد لا يعني اعتماداً طبياً أو أمنياً. لا يوجد RLS بسياسات. يلزم: اختبارات الأدوار، تدقيق أمني، نسخ/استعادة مجرّبان، ومراجعة تشريعات حماية البيانات قبل إدخال بيانات حقيقية.
