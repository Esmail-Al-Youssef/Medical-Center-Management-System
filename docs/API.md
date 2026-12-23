# الواجهة البرمجية (قراءة فقط) وWebhooks

## المفاتيح
- من لوحة Django الإدارية (المسار السري `MCMS_ADMIN_URL`) ← «مفاتيح API» ← إضافة: يظهر المفتاح مرة واحدة. أو: `python manage.py create_api_key "اسم الجهة" --scopes appointments:read,patients:read`.
- الصلاحيات: `appointments:read` و`patients:read`. المفتاح يُخزَّن مجزّأً (SHA-256) ولا يمكن استرجاعه.
- الاستخدام: `Authorization: Bearer mcms_xxxxxxxx_...` — الحد 120 طلباً في الدقيقة لكل مفتاح.

## النقاط (GET فقط)
| المسار | الصلاحية | الوصف |
|---|---|---|
| `/api/v1/ping/` | أي مفتاح | فحص المفتاح |
| `/api/v1/appointments/?from=YYYY-MM-DD&to=YYYY-MM-DD&status=` | appointments:read | المواعيد (أقصى 92 يوماً و200 صف) بلا أسماء مرضى (الرقم الطبي فقط) |
| `/api/v1/patients/?medical_number=` | patients:read | بيانات تعريفية أساسية لمريض واحد |

## Webhooks
- من لوحة الإدارة ← «نقاط Webhook». الأحداث: `appointment.created`، `appointment.cancelled`، `payment.recorded`.
- العنوان https فقط وعام (تُحظر الشبكات الداخلية لمنع SSRF).
- الجسم JSON: `{"event":..., "occurred_at":..., "data":{...}}` بلا بيانات سريرية. التوقيع في الترويسة `X-MCMS-Signature: sha256=<HMAC-SHA256(secret, body)>` — تحقق منه دائماً.
- إعادة المحاولة 6 مرات بفواصل متزايدة ثم يُعلَّم «فشل نهائياً» (راجع «عمليات تسليم Webhook»). تُرسل كل دقيقة من حاوية `scheduler`.
