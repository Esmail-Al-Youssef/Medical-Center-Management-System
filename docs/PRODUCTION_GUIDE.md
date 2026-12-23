# دليل النشر الإنتاجي (خادم دائم + HTTPS)

## المتطلبات
- خادم Ubuntu 22.04/24.04 (2 vCPU / 4GB RAM / 40GB كافية لمركز صغير–متوسط).
- نطاق (domain) يشير سجل A فيه إلى عنوان الخادم.
- مفتاح SSH للدخول.

## 1) تحصين الخادم (مرة واحدة)
```bash
sudo bash scripts/linux/harden_server.sh            # جدار ناري + fail2ban + تحديثات تلقائية + Docker
# بعد التأكد أن مفتاح SSH يعمل:  sudo bash scripts/linux/harden_server.sh --disable-ssh-password
```

## 2) التثبيت بأمر واحد
```bash
scripts/linux/install.sh clinic.example.com
```
ينشئ `.env` بأسرار عشوائية (SECRET_KEY، كلمة قاعدة البيانات، مسار إداري سري)، يبني الصور، يرحّل القاعدة، يشغّل: db + web + **caddy (HTTPS تلقائي)** + scheduler + backup، ثم ينشئ مدير النظام.
الإعدادات الافتراضية الآمنة: 2FA إلزامي لدور ADMIN، مهلة خمول 30 دقيقة، CSP مُفعّل.

تحقّق: `curl https://clinic.example.com/readyz/` ← `{"status":"ok"...}`

## 3) ما يعمل تلقائياً
| الخدمة | الوظيفة |
|---|---|
| `backup` | `pg_dump` يومي إلى `./backups` والاحتفاظ بـ 14 يوماً (`BACKUP_KEEP_DAYS`) |
| `scheduler` | كل ساعة: تنبيه صلاحية الأدوية + تذكير المواعيد (آمن التكرار) |
| `caddy` | شهادة Let's Encrypt وتجديدها تلقائياً، ضغط، ترويسات أمان |
| فحص الصحة | `/healthz/` (حيّ) و`/readyz/` (قاعدة + كاش) ويستخدمها Docker |

المرفقات الطبية (media) لا تُنسخ في النسخ اليومي: شغّل `scripts/linux/backup_docker.sh` عبر cron (مثال: `0 3 * * * cd /opt/mcms && scripts/linux/backup_docker.sh`) وانسخ مجلد `backups/` إلى مكان خارج الخادم (rclone/S3/جهاز آخر) — **نسخة على الخادم نفسه ليست نسخة احتياطية كاملة**.

## 4) التحديث
```bash
scripts/linux/update.sh        # نسخة احتياطية ← بناء ← ترحيل ← تشغيل ← فحص readyz
```

## 5) الاستعادة
`scripts/linux/restore_docker.sh <ملف.dump>` — جرّبها على قاعدة فارغة مرة قبل الاعتماد عليها.

## 6) طبقات الحماية المضمّنة
- HTTPS إلزامي + HSTS، كوكيز Secure/HttpOnly/SameSite، CSRF.
- CSP صارمة (لا سكربتات مضمّنة)، Permissions-Policy، منع تخزين الصفحات الخاصة (`no-store`)، X-Frame-Options DENY.
- حدّ محاولات الدخول (5/مستخدم، 20/IP كل 15 دقيقة) في كاش مشترك بين العمال + تحديد معدل في nginx إن استُخدم.
- تحقق بخطوتين TOTP (إلزامي لأدوار تختارها: `MCMS_REQUIRE_2FA_ROLES`)، مهلة خمول، إلزام تغيير كلمة المرور المؤقتة.
- لوحة Django الإدارية على مسار سري (`MCMS_ADMIN_URL`).
- سجل نشاط (AuditLog) لكل وصول/تعديل حساس + سجل أمني `mcms.security` (دخول/فشل/خروج) في سجل الحاوية.
- المرفقات خلف تحقق صلاحيات (لا ملفات عامة) + فحص ClamAV للأشعة عند تفعيله.
- حاويات بمستخدم غير root، قاعدة البيانات غير مكشوفة للإنترنت، جدار ناري 22/80/443 فقط.

## 7) قائمة ما قبل التشغيل الفعلي
1. `docker compose ... run --rm release` ينجح (يشغّل أيضاً `check --deploy`).
2. فعّل 2FA وخزّن رموز الاسترداد الثمانية التي تظهر مرة واحدة (والبديل: `disable_2fa`).
3. اختبر استعادة نسخة احتياطية على قاعدة تجريبية.
4. عيّن `security.txt` الحقيقي في `templates/security.txt`.
5. اضبط `MCMS_REMINDER_BACKEND=webhook` إن أردت رسائل SMS/واتساب فعلية.
6. اضبط `RADIOLOGY_CLAMAV_HOST` إن كنت سترفع صور أشعة.
7. راقب: `docker compose logs -f web | grep mcms.security`.

## 8) بدائل
- nginx بدل Caddy: `docker-compose.tls.yml` مع شهادات في `./certs`.
- مراقبة أخطاء: عيّن `SENTRY_DSN` وثبّت `sentry-sdk` (لا ترسل بيانات شخصية).
