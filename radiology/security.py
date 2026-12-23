"""Fail-closed malware scanning for private radiology uploads.

Requires a reachable ClamAV clamd TCP daemon. No medical file is accepted
when the scanner is absent, unreachable, times out, or returns an unknown
response. The scanner receives content only; filenames and patient data are
never sent as scan metadata.
"""
from django.utils.translation import gettext as _
import socket
import struct

from django.conf import settings
from django.core.exceptions import ValidationError


def scan_radiology_file_for_malware(uploaded_file):
    host = getattr(settings, "RADIOLOGY_CLAMAV_HOST", "")
    port = int(getattr(settings, "RADIOLOGY_CLAMAV_PORT", 3310))
    timeout = float(getattr(settings, "RADIOLOGY_CLAMAV_TIMEOUT", 10))
    if not host:
        raise ValidationError(
            _("رفع مرفقات الأشعة متوقف: خدمة فحص البرمجيات الخبيثة غير مهيأة.")
        )

    try:
        uploaded_file.seek(0)
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            connection.sendall(b"zINSTREAM\0")
            while True:
                chunk = uploaded_file.read(64 * 1024)
                if not chunk:
                    break
                connection.sendall(struct.pack("!I", len(chunk)))
                connection.sendall(chunk)
            connection.sendall(struct.pack("!I", 0))
            # TCP is a byte stream: one recv() is not guaranteed to contain the
            # complete clamd reply. In z-mode clamd terminates its response with
            # NUL, so read until that delimiter and fail closed on EOF/oversize.
            response_parts = bytearray()
            while b"\x00" not in response_parts:
                chunk = connection.recv(min(1024, 4096 - len(response_parts)))
                if not chunk:
                    raise ValueError("ClamAV response ended before its terminator")
                response_parts.extend(chunk)
                if len(response_parts) > 4096:
                    raise ValueError("ClamAV response exceeded the allowed size")
            response = bytes(response_parts).split(b"\x00", 1)[0].decode(
                "utf-8", errors="replace"
            ).strip("\r\n ")
    except (OSError, TimeoutError, ValueError) as exc:
        raise ValidationError(
            _("تعذر إكمال فحص أمان الملف؛ لم يتم حفظ المرفق.")
        ) from exc
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError):
            pass

    if response.endswith(" OK"):
        return True
    if response.endswith(" FOUND"):
        raise ValidationError(_("رفض النظام الملف لأنه يحتوي على محتوى ضار."))
    raise ValidationError(_("أعادت خدمة فحص الملفات استجابة غير موثوقة؛ رُفض الرفع."))
