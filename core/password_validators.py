"""مدققات كلمات المرور بنصوص عربية مملوكة للمشروع.

نصوص Django الافتراضية قد تظهر بالإنجليزية داخل واجهة عربية، لذلك نغلّف المدققات
الأربعة القياسية ونعيد رفع الخطأ نفسه (الرمز code والمعاملات params كما هي) برسالة
مترجمة عبر كتالوج المشروع (عربي افتراضياً، وإنجليزي من locale/en). لا يتغير أي شرط تحقق.
"""
from django.contrib.auth import password_validation as pv
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


class _ArabicMessagesMixin:
    """يستبدل رسالة الخطأ ونص المساعدة مع الإبقاء على منطق المدقق الأصلي."""

    error_messages = {}
    help_message = ""

    def validate(self, password, user=None):
        try:
            super().validate(password, user)
        except ValidationError as exc:
            message = self.error_messages.get(exc.code)
            if message is None:
                raise
            raise ValidationError(message, code=exc.code, params=exc.params) from exc

    def get_help_text(self):
        return self.help_message % self._help_params()

    def _help_params(self):
        return {}


class ArabicMinimumLengthValidator(_ArabicMessagesMixin, pv.MinimumLengthValidator):
    error_messages = {
        "password_too_short": _("كلمة المرور قصيرة جداً. يجب أن تتكوّن من %(min_length)d أحرف على الأقل."),
    }
    help_message = _("يجب أن تتكوّن كلمة المرور من %(min_length)d أحرف على الأقل.")

    def _help_params(self):
        return {"min_length": self.min_length}


class ArabicCommonPasswordValidator(_ArabicMessagesMixin, pv.CommonPasswordValidator):
    error_messages = {
        "password_too_common": _("كلمة المرور هذه شائعة جداً. اختر كلمة أصعب في التخمين."),
    }
    help_message = _("يجب ألا تكون كلمة المرور من كلمات المرور الشائعة.")


class ArabicNumericPasswordValidator(_ArabicMessagesMixin, pv.NumericPasswordValidator):
    error_messages = {
        "password_entirely_numeric": _("كلمة المرور لا يجوز أن تتكوّن من أرقام فقط."),
    }
    help_message = _("يجب ألا تتكوّن كلمة المرور من أرقام فقط.")


class ArabicUserAttributeSimilarityValidator(_ArabicMessagesMixin, pv.UserAttributeSimilarityValidator):
    error_messages = {
        "password_too_similar": _("كلمة المرور تشبه بيانات حسابك (%(verbose_name)s) كثيراً."),
    }
    help_message = _("يجب ألا تشبه كلمة المرور بيانات حسابك الشخصية كثيراً.")
