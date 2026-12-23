from django.contrib.auth.password_validation import password_validators_help_texts, validate_password
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils import translation


class ArabicPasswordValidatorsTests(SimpleTestCase):
    def _messages(self, password, lang="ar"):
        with translation.override(lang):
            try:
                validate_password(password)
            except ValidationError as exc:
                return list(exc.messages)
        return []

    def test_too_short_message_is_arabic_and_has_length(self):
        messages = self._messages("Ab1!")
        self.assertTrue(any("9" in m and "قصيرة" in m for m in messages), messages)
        self.assertFalse(any("This password" in m for m in messages), messages)

    def test_numeric_and_common_messages_are_arabic(self):
        messages = self._messages("123456789")
        self.assertTrue(any("أرقام فقط" in m for m in messages), messages)
        self.assertTrue(any("شائعة" in m for m in messages), messages)

    def test_english_messages_when_language_is_english(self):
        messages = self._messages("Ab1!", lang="en")
        self.assertTrue(any("too short" in m.lower() for m in messages), messages)
        self.assertFalse(any("قصيرة" in m for m in messages), messages)

    def test_valid_password_passes(self):
        self.assertEqual(self._messages("Tr0ub4dor&Green-Lamp"), [])

    def test_help_texts_are_arabic(self):
        with translation.override("ar"):
            texts = password_validators_help_texts()
        self.assertTrue(texts)
        self.assertFalse(any("Your password" in t for t in texts), texts)
