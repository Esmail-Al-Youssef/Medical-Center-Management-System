"""TOTP (RFC 6238) بالمكتبة القياسية فقط: متوافق مع Google Authenticator / Microsoft Authenticator / Authy."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6


def generate_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret, counter, digits=DIGITS):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(value).zfill(digits)


def current_code(secret, at=None, digits=DIGITS):
    return _hotp(secret, int((time.time() if at is None else at) // STEP), digits)


def verify(secret, code, at=None, window=1):
    """يعيد رقم العدّاد (counter) المطابق أو None. نافذة ±1 خطوة (30 ث) لتسامح فارق الساعة."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS or not secret:
        return None
    counter = int((time.time() if at is None else at) // STEP)
    for delta in range(-window, window + 1):
        if hmac.compare_digest(_hotp(secret, counter + delta), code):
            return counter + delta
    return None


def provisioning_uri(secret, account, issuer):
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


def group(secret):
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ---- رموز الاسترداد (تُخزَّن مجزّأة؛ كل رمز يُستخدم مرة واحدة) ----
import hashlib
import secrets as _secrets

RECOVERY_COUNT = 8
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def _norm_recovery(code):
    return "".join(ch for ch in str(code).lower() if ch.isalnum())


def _hash_recovery(code):
    return hashlib.sha256(_norm_recovery(code).encode()).hexdigest()


def generate_recovery_codes(count=RECOVERY_COUNT):
    """يعيد (الرموز الظاهرة للمستخدم مرة واحدة، السلسلة المجزّأة للتخزين)."""
    codes = []
    for _ in range(count):
        raw = "".join(_secrets.choice(_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, "\n".join(_hash_recovery(c) for c in codes)


def consume_recovery(stored, code):
    """إن طابق الرمز أحد المخزَّنين يعيد (True, المتبقي) وإلا (False, stored)."""
    target = _hash_recovery(code)
    hashes = [h for h in (stored or "").split("\n") if h]
    for h in hashes:
        if _secrets.compare_digest(h, target):
            hashes.remove(h)
            return True, "\n".join(hashes)
    return False, stored
