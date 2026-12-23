# نظام التصميم V7 — «Clinical Precision + Human Care»

مصدر الحقيقة الوحيد للألوان والمسافات والحواف والظلال والحركة والخطوط: `static/css/mc-tokens.css`.
باقي ملفات CSS تستهلك هذه المتغيرات ولا تعرّف ألواناً خاصة بها (باستثناء لوحة هوية المنصة الداكنة الثابتة في صفحة الدخول وبطاقة الترحيب).

## الألوان
| الدور | فاتح | داكن |
|---|---|---|
| خلفية الصفحة | #F4F7FA | #0A1522 |
| سطح رئيسي | #FFFFFF | #112338 |
| سطح ثانوي | #EEF3F6 | #182E48 |
| نص أساسي | #17324D | #E9F0F6 |
| نص ثانوي | #536B7A | #A6B7C6 |
| Clinical Teal | #0E6B78 (زر/تركيز #0B5C68) | #5CC9D4 (زر #2FA6B5) |
| نجاح / تحذير / خطر / معلومة | #176B50 / #8A5A0A / #A12F3C / #1D4F73 | #5FCFA1 / #EBBB66 / #FF909A / #86BDEB |

التحقق من التباين (WCAG 2.2 AA) فعلياً: `python scripts/check_contrast.py` (يفحص النص العادي ≥ 4.5:1 ومكوّنات الواجهة/التركيز ≥ 3:1 في الوضعين). النتيجة المسجلة: failed=0.

## الخطوط والمقاسات
Cairo (عربي) + Plus Jakarta Sans (لاتيني/أرقام) كما هي. المقاييس: `--fs-page-title/section-title/card-title/body/secondary/table/label/button/kpi`. الأرقام الطبية والمالية بـ `font-variant-numeric: tabular-nums`.

## المسافات والحواف والظلال
مسافات: 4/8/12/16/24/32/40/48. حواف: 8 (حقول صغيرة) / 10 (أزرار وحقول) / 14 (بطاقات) / 18 (نوافذ). ظلال خفيفة ثلاث درجات (`--shadow-sm/md/lg`). تدرج الأزرار القديم أُلغي (`--mc-grad` = لون ثابت).

## الحركة
قصيرة وهادئة (`--mc-motion-fast/base`)، لا حركة مستمرة في الخلفية، وتُعطَّل مع `prefers-reduced-motion` ومفتاح الحركة الموجود (`data-motion-active="0"`).

## الاتجاه
خصائص منطقية (`inline-*`، `margin-inline`، `inset-inline`) في ملفات الدخول والمصادقة والمكونات الجديدة؛ `dir` يتبع اللغة.

## الشعار والهوية
`static/img/logo-mark.svg` (ملوّن)، `logo-mark-mono.svg` (أحادي)، `icon-192.png`/`icon-512.png` (PWA)، ورمز `#i-logo` في `templates/includes/icons.html` (يتبع ألوان الثيم). الرمز: عقد سجلات تتجمع في نقطة واحدة = السجل الموحّد. هوية المنصة منفصلة عن اسم/شعار المستشفى (`clinic.display_name`, `clinic.has_logo`) ولم يُمسّا.

## أدوات المعاينة (بدون Django)
`scripts/preview_auth.py`، `scripts/preview_dashboard.py`، `scripts/preview_pages.py`: تُنتج لقطات Chromium لقوالب تُرسم بمحاكي قوالب مبسّط وبيانات عيّنة. للتحقق البصري فقط، لا للحكم على المنطق.

## طبقات CSS وترتيب التحميل (V7)
ترتيب الطبقات (الأخيرة تغلب): `bs-fix, vendor, reset, tokens, base, layout, components, utilities, overrides, legacy, system`.
- `mc-tokens.css`: المتغيرات فقط.
- `mc-core / mc-components / mc-forms / mc-dashboard / mc-modules / mc-bootstrap-bridge`: القواعد التاريخية؛ ما كان منها خارج أي طبقة نُقل إلى `legacy` كي لا يغلب النظام الموحّد.
- **`mc-system.css` (طبقة `system`): المرجع النهائي** للأزرار (solid/tonal/neutral × sm/md/lg)، ترويسة الصفحة (`.mc-hero--page`)، البطاقات واللوحات، بطاقات KPI، الجداول، الشارات، النماذج، التبويبات، الترقيم، التنبيهات، الحالات الفارغة، الشريط الجانبي والعلوي.
- قاعدة العمل: أي تغيير في شكل مكوّن مشترك يُكتب في `mc-system.css` فقط. لا `!important` (الطبقة الأخيرة تغلب بلا حاجة).
- أدوات الفحص: `scripts/check_contrast.py`، `scripts/check_patterns.py`، ومعاينة `scripts/preview_*.py`.
