# معمارية النظام

## التطبيقات ومسؤولياتها
| التطبيق | النماذج الرئيسية |
|---|---|
| `config` | الإعدادات (`settings/base, development, production, tunnel, local_waitress`)، `urls.py`، `wsgi.py` |
| `core` | `TimeStampedModel`, `SoftDeleteModel`, `RoleRequiredMixin`, `OwnedRecordMixin`, middleware اللغة، context processors، وسوم القوالب، صفحات الأخطاء، أمر `check_all_pages` |
| `accounts` | `User` (مع `role` و`must_change_password`)، `PasswordResetOTP`، `PasswordAdminEvent`؛ الدخول/الخروج، تغيير واستعادة كلمة المرور (رابط وOTP)، إدارة الموظفين `staff/`، وإدارة كلمات المرور `passwords/` (ADMIN فقط) |
| `departments` | `Specialty, Clinic, Doctor, Nurse, WorkSchedule, Unavailability` |
| `patients` | `Patient` |
| `appointments` | `Appointment` (منع تعارض الحجز عبر قيد PostgreSQL `btree_gist` ومعاملات) |
| `reception` | `CheckIn` |
| `medical_records` | `Visit, VitalSigns, AuditLog` |
| `referrals` | `Referral, ReferralStatusHistory` + `state_machine.py` |
| `followups` | `FollowUp` |
| `laboratory` | `LabTest, LabOrder, LabOrderItem` |
| `radiology` | `RadiologyOrder` + مرفقات (تحقق ساكن + ClamAV) |
| `pharmacy` | `Supplier, Medication, StockBatch, PurchaseOrder(+Item), Prescription(+Item), DispenseRecord, StockMovement` |
| `billing` | `Invoice, InvoiceItem, Payment` |
| `accounting` | `CashSession, CashMovement, Expense, SupplierBill, SupplierSettlement` |
| `notifications` | `Notification` + `services.create_notification` |
| `tenancy` | عضوية المستخدم في المستشفى (`HospitalMembership`) ؛ تعيين الفروع يبقى في `User.branches` ويُتحقق منه ضمن مستشفى المستخدم؛ `core.Hospital` هو المستأجر وكل فرع يتبع مستشفى واحداً |
| `subscriptions` | الباقات والأسعار والاشتراك والدفعات اليدوية وسجل الأحداث، وخدمة منع الكتابة عند «قراءة فقط» (`guard` + `SubscriptionMiddleware`) |
| `unified_record` | السجل الطبي الموحّد: موافقات، مدخلات سريرية، وصول طارئ، أربعة سجلات للإضافة فقط |
| `platform_console` | لوحة مالك المنصة: المستشفيات، ماجيك الإنشاء، الباقات، تأكيد الدفعات |
| `dashboard` | لوحة التحكم والتقارير (قراءة فقط) |

مسارات URL: كل تطبيق تحت بادئته (`/patients/`, `/billing/`, ...) بـ namespace مطابق لاسمه، ولوحة التحكم على `/`، و`/i18n/setlang/` لتبديل اللغة.

## اتجاه الاعتماديات
`core ← accounts ← tenancy ← departments ← patients ← appointments ← medical_records ← referrals ← followups ← billing ← notifications`، ثم التطبيقات اللاحقة (laboratory, radiology, pharmacy, accounting, reception). `dashboard` يقرأ من الجميع ولا يستورده أحد. لا استيراد عكسي لتفادي الدوران.

## الصلاحيات
- حقل `User.role` (عشرة أدوار) ثابت النصوص (`TextChoices`).
- الفحص في الخادم دائماً عبر `RoleRequiredMixin` (أو decorator) وليس بإخفاء الروابط. `OwnedRecordMixin` واجهة يطبّقها كل تطبيق لتقييد `get_queryset()` بنطاق المستخدم، فلا يكفي تخمين المعرّف في الرابط للوصول لسجل غير مصرّح به.
- دور ADMIN داخل التطبيق مستقل عن `is_staff/is_superuser` في Django Admin.
- اختبار شامل `core/test_role_smoke.py` يفتح كل صفحة بكل دور.

## قواعد مهمة
- **آلة حالات التحويل**: تغيير `Referral.status` يتم فقط عبر `referrals.state_machine.transition()`؛ تُرفض الانتقالات خارج الجدول (`REFERRAL_TRANSITIONS`) أو من غير الطرف المخوّل، ويُسجَّل كل انتقال في `ReferralStatusHistory`. `DECLINED` و`CANCELLED` نهائيتان.
- **المالية**: لا حذف فعلي للدفعات؛ المدفوعات والقيود idempotent؛ سعر التحليل يُحفظ كلقطة وقت الطلب؛ مفتاح مصدر فريد لبنود الفواتير الآلية.
- **المخزون**: منع الرصيد السالب والصرف المكرر؛ كل حركة تُسجَّل في `StockMovement` (مع trigger في PostgreSQL)؛ استلام المخزون يتطلب فاعلاً مخوّلاً.
- **AuditLog**: (`model_name, object_id, action, performed_by, details`) للعمليات الحساسة، دون بيانات طبية كاملة أو كلمات مرور.
- **إدارة كلمات المرور** (`accounts/password_admin.py` للمنطق، `password_admin_views.py` للعرض): ADMIN فقط؛ كل إجراء (تعيين/توليد مؤقتة/إلزام تغيير/إنهاء جلسات) POST يتطلب إعادة إدخال كلمة مرور المدير، ويُحدّ بـ5 محاولات فاشلة و20 إجراءً ناجحاً كل 15 دقيقة لكل مدير. لا يدير المدير حسابه من هنا، ولا يدير حسابات `is_staff/is_superuser` إلا superuser، ولا حسابات PATIENT. الكلمة المؤقتة تُعرض مرة واحدة في الرد ولا تُخزَّن في أي مكان. كل إجراء يُسجَّل في `PasswordAdminEvent` (المنفذ، الهدف، IP، نوع الإجراء) وفي `LogEntry`، دون أي كلمة مرور أو تجزئة. جدول التدقيق للقراءة فقط في Django Admin.
- **إلزام تغيير كلمة المرور**: `accounts.middleware.MustChangePasswordMiddleware` (بعد `MessageMiddleware`) يحوّل كل طلب من مستخدم `must_change_password=True` إلى صفحة التغيير، ويستثني التغيير والخروج وتبديل اللغة. يزول الإلزام تلقائياً عند حفظ المستخدم كلمة مروره بنفسه (تغيير أو استعادة) عبر `ClearForcedPasswordChangeMixin`، ويُرفض إبقاء الكلمة المؤقتة نفسها.
- **المرفقات**: `/media/` غير متاح مباشرة؛ التنزيل عبر `radiology:file_download` بعد فحص الدور والنطاق.

## الواجهة
- `templates/base.html` (هيكل فقط) + `templates/includes/`: `sidebar`, `topbar`, `display_controls` (المظهر/اللغة)، `messages`، `breadcrumbs`, `pagination`, `icons`، ومكوّنات قابلة لإعادة الاستخدام: `stat_card`, `empty_state`, `status_badge`, `skeleton`, `toast`, `confirm_modal`, `form_field`, `line_chart`. القوالب الأخرى في مجلد لكل وحدة.
- `static/css` (بترتيب التحميل): `mc-tokens` (الألوان/المسافات/الظلال) ← `mc-core` (reset/base/layout) ← `mc-forms` ← `mc-dashboard` ← `mc-components` (skeleton/toast/field) ← `mc-modules` (الوحدات + نظام البطاقات في آخره) ← `mc-bootstrap-bridge` (طبقة `bs-fix`). كلها داخل `@layer` بترتيب: bs-fix, vendor, reset, tokens, base, layout, components, utilities, overrides. `login.css` لصفحات الدخول؛ `bootstrap-rtl/ltr-layer` يلفّ Bootstrap في طبقة vendor.
- `static/js`: `mc-theme-init` (الثيم قبل الرسم) و`mc-app` (الثيم/اللغة/ملء الشاشة/الظهور/العدّادات/الشريط الجانبي) و`mc-dashboard` و`formset-add` (إضافة نماذج formset عبر `data-formset-*`) و`login-bridge` و`print`.
- الترجمة: `locale/en/LC_MESSAGES/django.po|mo`؛ اللغة الافتراضية العربية ويُفعَّل الإنجليزية عبر الكوكي.

- **مصدر الألوان الوحيد**: `mc-tokens.css` (hex فقط؛ حُذف تكرار oklch). `scripts/check_contrast.py` يحسب نسب WCAG من القيم الفعلية للوضعين. أدوات Bootstrap اللونية (`.bg-white`, `.text-muted`...) تأتي بـ `!important` في طبقة vendor فلا يغلبها إلا `!important` في طبقة سابقة لها: لذلك `bs-fix` تسبق vendor في ترتيب الطبقات.

## دليل الواجهة (CSS والمكوّنات) — بعد إعادة التصميم
**ترتيب الطبقات** (`@layer bs-fix, vendor, reset, tokens, base, layout, components, utilities, overrides`) ومصدر الألوان الوحيد `mc-tokens.css` (hex فقط). الجسر `mc-bootstrap-bridge.css` (طبقة `bs-fix`) هو المكان الوحيد لقواعد `!important`: لأن `!important` في طبقة أقدم يغلب الأحدث، فتغلب `bs-fix` أدوات Bootstrap اللونية.
**الحركات:** كل المدد من `--mc-motion-*` في tokens؛ `mc-motion.js` (سكربت حاجب) يثبّت `data-motion="on"` و`data-motion-active="1"` على `<html>` (الحركات مفعّلة دائماً بقرار المنتج، بلا مفتاح ولا متابعة لإعداد النظام)؛ لا تستخدم `@media (prefers-reduced-motion)` في CSS جديد، بل `html[data-motion-active="1"]` للتفعيل ويكفي مفتاح القتل الشامل للتعطيل. `mc-ui.js`: انتقالات الصفحات، شاشة الخروج (`data-logout`)، toasts، منع الإرسال المزدوج (`data-no-busy` للاستثناء، `data-busy-text` لنص الزر، `data-no-transition` لتخطي الانتقال).
**المكوّنات المشتركة** (`templates/includes/`): `page_header`، `form_field`، `chip_field`، `switch_field`، `form_errors`، `form_foot`، `status_badge`/`appt_status_badge`، `stat_card`، `empty_state`، `skeleton`، `toast`، `confirm_modal`، `pagination`، `breadcrumbs`.
**قواعد إضافة صفحة جديدة:** ارثِ `base.html` ← غلاف `<div class="mc-module-page">` ← `page_header` ← لوحات `mc-panel` (`mc-panel-head`/`mc-panel-body`) ← جداول `table table-hover align-middle mc-table-stack` داخل `table-responsive-mc` مع `data-label` لكل `td` ← حالات فارغة عبر `empty_state` ← نماذج داخل `mc-form-panel` بـ`mc-form-grid` و`form_field` و`form_foot`. لا `style=""` ولا hex ولا `<style>` ولا أصناف Bootstrap اللونية (`bg-white`, `table-light`, `rounded-pill`)؛ كل نص داخل `{% trans %}` ثم `compile_po.py`.
**صفحة الدخول:** مستقلة بلوحة ألوانها: `templates/accounts/login.html` (هيكل) + `static/css/login-page.css` + `static/js/login-page.js` (يتضمن صورة القلب كـbase64 بحجم ~1.87MB في السطر 70). صفحتا 400/500 مستقلتان تماماً (بلا static/url/extends).
**أدوات المعاينة:** `scripts/preview_templates.py` (محاكٍ مبسّط للقوالب) + `preview_pages.py` + `preview_dashboard.py` + `test_motion.py` (Playwright). للمعاينة البصرية فقط لا للمنطق.


**الصورة الشخصية:** `User.avatar` (FileField بلا Pillow؛ التحقق بالامتداد والحجم وبصمة الملف في `AvatarForm`)، مسار الرفع `avatars/u<pk>_<uuid>.<ext>`، العرض عبر `accounts:avatar` (تسجيل دخول مطلوب؛ المريض يرى صورته فقط، `nosniff`)، الصفحة `accounts:profile`. المكوّن `.mc-user-avatar` (صورة أو حرف أول) في `mc-components.css`. الترحيل `accounts/0009` idempotent (`ADD COLUMN IF NOT EXISTS`).
