# نظام إدارة المستشفيات والمراكز الطبية (MCMS)

منصة SaaS متعددة المستشفيات: Django 5.2 + PostgreSQL + Bootstrap 5 (RTL/LTR) + whitenoise + waitress/gunicorn. واجهة عربية افتراضياً مع الإنجليزية، ووضع فاتح/داكن.

> **حالة التحقق:** آخر تشغيل فعلي موثّق على جهاز المالك هو **V5_FIX1** (strict: 111 اختباراً OK، compat: 602 اختباراً OK). كل ما بعده (V6 الهوية البصرية، V7 توحيد الواجهة، التنظيف النهائي) تغييرات واجهة وتنظيف مُتحقَّق منها بالفحص الساكن واللقطات فقط، والاختبارات **غير مُشغَّلة** عليها بعد. التفاصيل في [docs/TEST_REPORT.md](docs/TEST_REPORT.md).
>
> **حالة الاعتماد:** مرشح للتشغيل والاختبار، وليس نظاماً طبياً معتمداً. سياسات PostgreSQL RLS غير مفعّلة افتراضياً ولم يخضع لتدقيق أمني مستقل. لا تُدخل بيانات مرضى حقيقية قبل مراجعة الصلاحيات واختبارات PostgreSQL وسياسة النسخ الاحتياطي والاستعادة.

## البنية
| المستوى | الوصف |
|---|---|
| المستشفى (`Hospital`) | وحدة العزل الأساسية؛ لا تتشارك مستشفيات البيانات. |
| الفرع (`Branch`) | يتبع مستشفى واحداً بالضبط. |
| مالك المنصة | `ADMIN` غير مرتبط بفرع: يدير المستشفيات والاشتراكات، ويدخل سياق مستشفى بتدقيق كامل. |
| المدير الأساسي | مدير واحد لكل مستشفى؛ المساعدون بصلاحيات ممنوحة صراحةً فقط. |

الوحدات: accounts، tenancy، subscriptions، platform_console، departments، patients، appointments، reception، medical_records، unified_record، referrals، followups، laboratory، radiology، pharmacy، billing، accounting، notifications، integrations، portal، dashboard، core. التفاصيل: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

الأدوار: ADMIN، RECEPTIONIST، DOCTOR، NURSE، FOLLOWUP_STAFF، ACCOUNTANT، PATIENT، LAB_TECHNICIAN، PHARMACIST، RADIOLOGY_TECHNICIAN.

## التشغيل
**Windows** (PowerShell 5.1+، Python 3.11+ في PATH، PostgreSQL 14+ مع `psql`):

```powershell
.\run_all.bat
```
أول مرة: ينشئ `venv` و`.env` (مفتاح وكلمة مرور عشوائيان)، ثم الدور والقاعدة إن لم يوجدا، ويطبّق الهجرات ويشغّل الفحوص، ثم يعرض خيار الاختبارات (Enter للتخطي، `Q` سريع، `R` كامل)، ثم يشغّل الموقع على `http://127.0.0.1:8000/`. ينشئ مالك المنصة تفاعلياً إن لم يوجد؛ **لا توجد حسابات ولا بيانات افتراضية.**

- `run_tunnel.bat`: رابط عام مؤقت (DEMO فقط).
- `powershell -File start.ps1 -SetupOnly`: تجهيز بلا تشغيل.
- **Linux/macOS:** `./run_all.sh`. **Docker/الإنتاج:** [docs/PRODUCTION_GUIDE.md](docs/PRODUCTION_GUIDE.md).

> `.env` لا يُضمَّن في أي حزمة. عند فتح الحزمة بمجلد جديد انسخ `.env` القديم إليه.

## الفحص والاختبار
**فحوص ثابتة (لا تحتاج Django ولا قاعدة بيانات):**
```powershell
python scripts\static_audit.py            # القوالب/الروابط/الـ views
python scripts\check_patterns.py          # أنماط أخطاء حدثت فعلاً (استيراد، atomic، سكربتات، قوالب)
python scripts\check_template_balance.py  # توازن وسوم القوالب
python scripts\check_po_coverage.py       # نصوص عربية بلا ترجمة (الهدف missing=0)
python scripts\check_contrast.py          # تباين WCAG من tokens (الوضعان)
python scripts\compile_po.py              # يولّد django.mo بعد تعديل django.po
```
**اختبارات Django** (`run_all.bat` يشغّلها بمجموعتين: `strict` بالوضع الآمن و`compat` للانحدار القديم):
```powershell
.\venv\Scripts\python.exe manage.py test --tag strict
.\venv\Scripts\python.exe manage.py test --exclude-tag strict
```
تحتاج دوراً بصلاحية `CREATEDB` (قاعدة `test_<DB_NAME>`) والإضافة `btree_gist`. أخطاء شائعة: `permission denied to create database` ← امنح `CREATEDB` لحساب الاختبار؛ `extension "btree_gist"` ← ثبّتها بمسؤول على `template1`.

## الواجهة والهوية البصرية
نظام تصميم واحد: [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) (الألوان والخطوط والمكوّنات)، وجرد القوالب [docs/UI_INVENTORY_V7.md](docs/UI_INVENTORY_V7.md)، ولقطات الفحص [docs/VISUAL_QA_V7.md](docs/VISUAL_QA_V7.md). بعد أي تعديل CSS/JS شغّل `run_all.bat` (يُجري `collectstatic`) وافتح الموقع بنافذة خاصة.

## الملفات الأساسية
| الملف | الدور |
|---|---|
| `run_all.bat` / `start.ps1` / `run_tunnel.bat` | التشغيل والإعداد على Windows |
| `run_all.sh` / `start.sh` | التشغيل على Linux/macOS |
| `reset_postgres_password.ps1` | تغيير آمن لكلمة مرور دور PostgreSQL |
| `scripts/backup_postgres.ps1`, `restore_postgres.ps1` | نسخ واستعادة (قاعدة + `media`) |
| `scripts/register_daily_tasks.ps1` | مهام يومية (تذكير المواعيد، انتهاء المخزون) |
| `Dockerfile`, `docker-compose*.yml`, `deploy/` | النشر على Linux (nginx + gunicorn + PostgreSQL) |

## المراجع
- [docs/INSTALL_RUN.md](docs/INSTALL_RUN.md) — التشغيل.
- [docs/OWNER_GUIDE.md](docs/OWNER_GUIDE.md) و[docs/HOSPITAL_MANAGER_GUIDE.md](docs/HOSPITAL_MANAGER_GUIDE.md) و[docs/STAFF_GUIDE.md](docs/STAFF_GUIDE.md) — أدلة الأدوار.
- [docs/MULTI_HOSPITAL.md](docs/MULTI_HOSPITAL.md) و[docs/RLS_AND_DB_ISOLATION.md](docs/RLS_AND_DB_ISOLATION.md) و[docs/SECURITY_REPORT.md](docs/SECURITY_REPORT.md) — العزل والأمان.
- [docs/PRODUCTION_GUIDE.md](docs/PRODUCTION_GUIDE.md) و[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) و[docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) — النشر والنسخ.
- [docs/API.md](docs/API.md) — الواجهة البرمجية وWebhooks.
- [docs/PENDING_DECISIONS.md](docs/PENDING_DECISIONS.md) — قرارات معلّقة. [docs/CHANGELOG.md](docs/CHANGELOG.md) — السجل. [docs/MANUAL_TEST_CHECKLIST.md](docs/MANUAL_TEST_CHECKLIST.md) — الفحص اليدوي.
