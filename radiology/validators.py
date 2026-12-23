"""Validation for private radiology attachments.

This is content-type screening, not malware scanning. Files must still be
stored privately and served only through the authenticated download view.
"""
from django.utils.translation import gettext as _, gettext_lazy as _lazy
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator

validate_radiology_extension = FileExtensionValidator(
    allowed_extensions=["dcm", "jpg", "jpeg", "png", "pdf"],
    message=_lazy("الامتدادات المسموحة: DCM وJPG وJPEG وPNG وPDF."),
)

MAX_RADIOLOGY_FILE_BYTES = 20 * 1024 * 1024


def validate_radiology_file_size(uploaded_file):
    if uploaded_file.size > MAX_RADIOLOGY_FILE_BYTES:
        raise ValidationError(_("الحد الأقصى لحجم ملف الأشعة أو التقرير هو 20 ميغابايت."))


def validate_radiology_file_content(uploaded_file):
    """Match the declared extension to a conservative file signature.

    JPEG/PNG/PDF/DICOM are supported. This rejects renamed executables and
    arbitrary content, but does not prove a file is benign or structurally
    safe. The stream position is restored for subsequent storage.
    """
    extension = Path(uploaded_file.name).suffix.lower().lstrip(".")
    try:
        uploaded_file.seek(0)
        header = uploaded_file.read(132)
    except (AttributeError, OSError) as exc:
        raise ValidationError(_("تعذر قراءة محتوى الملف للتحقق منه.")) from exc
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError):
            pass

    valid = {
        "jpg": header.startswith(b"\xff\xd8\xff"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
        "pdf": header.startswith(b"%PDF-"),
        "dcm": len(header) >= 132 and header[128:132] == b"DICM",
    }
    if not valid.get(extension, False):
        raise ValidationError(
            _("محتوى الملف لا يطابق امتداده أو أن نوع الملف غير مدعوم.")
        )
