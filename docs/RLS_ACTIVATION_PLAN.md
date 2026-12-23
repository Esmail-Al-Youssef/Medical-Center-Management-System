# خطة تفعيل RLS (خطوات فقط — RLS غير مفعّل في هذا التسليم)

**الحالة:** الكود موجود (`core/rls.py`، أوامر `install_rls` و`rls_status`، `RlsContextMiddleware`، `core/test_rls.py`) لكنه **معطّل** (`MCMS_RLS_ENABLED=0`) و**غير مُتحقَّق منه** على PostgreSQL حقيقي.
لماذا لم يُفعَّل: تفعيله يعدّل قاعدة البيانات (سياسات + FORCE) ويتطلب دور تطبيق محدوداً؛ خطأ هنا إما يعطّل النظام أو يعطي أماناً كاذباً. لا يُفعَّل إلا على نسخة تجريبية بعد نسخة احتياطية.

## 0) شروط مسبقة
1. نسخة احتياطية كاملة (`pg_dump`) وتجربة استرجاعها على قاعدة منفصلة.
2. تنفيذ أولاً على **قاعدة تجريبية** (نسخة من البيانات) وليس الإنتاج.
3. نجاح `.\run_all.bat` → `R` (strict + compat) بما فيها `core.test_strict_isolation_v9`.
4. دور التطبيق: **ليس superuser، بلا BYPASSRLS، وليس مالك الجداول**. دور الهجرات/المالك منفصل. لا تُنشأ كلمات مرور في الكود؛ تُدخَل يدوياً في `.env`.

## 1) فحص الحالة الحالية (آمن، قراءة فقط)
```
python manage.py rls_status
```
المتوقع قبل التثبيت: غير فعّال. دوّن دور الاتصال، وهل هو مالك الجداول أو BYPASSRLS.

## 2) تثبيت السياسات (بدور المالك فقط)
```
python manage.py install_rls --app-role <اسم دور التطبيق الموجود مسبقاً>
```
- ينفّذ `ENABLE` + `FORCE ROW LEVEL SECURITY` وسياسة `mcms_rls` (USING + WITH CHECK).
- يرفض دوراً superuser/BYPASSRLS. لا ينشئ أدواراً.

## 3) التحقق بدور التطبيق (هذا ما يثبت الفعالية)
```
python manage.py rls_status        # يفشل إن لم تكن فعّالة
python manage.py test core.test_rls
```
على PostgreSQL فقط (تُتخطى الاختبارات الخام خارجه). لا يُدّعى التفعيل قبل نجاح الأمرين.

## 4) التفعيل في التطبيق
ضع `MCMS_RLS_ENABLED=1` في `.env` ثم أعد التشغيل. الـ middleware يضبط `app.hospital_id` بـ `SET LOCAL` لكل معاملة؛ بلا مستشفى ⇒ لا صفوف.

## 5) اختبارات يدوية بعد التفعيل
- مستخدمان من مستشفيين: كل واحد يرى بياناته فقط في المرضى/المواعيد/الزيارات/الفواتير/المخزون.
- مالك المنصة داخل مستشفى مختار ثم تبديله: لا خلط.
- المهام الخلفية (`send_webhooks`، `send_appointment_reminders`) تعمل لكل مستشفى.
- لوحة Django Admin والأوامر (`manage.py`) لا تنكسر.
- إن استُخدم pgbouncer: وضع transaction فقط.

## 6) خطة التراجع
```
ALTER TABLE <table> NO FORCE ROW LEVEL SECURITY; ALTER TABLE <table> DISABLE ROW LEVEL SECURITY;
```
(لكل جدول مغطّى؛ القائمة من `rls_status`) ثم `MCMS_RLS_ENABLED=0` وأعد التشغيل. أو استرجع النسخة الاحتياطية.

## حدود معروفة (من `docs/RLS_AND_DB_ISOLATION.md`)
جداول الهوية/الإقلاع غير مغطّاة؛ الجداول الفرعية بلا `hospital`/`branch` مباشر تظهر في `uncovered_models`؛ صفوف `branch_id` الفارغة تختفي تحت RLS؛ الأداء غير مقيَّس.
