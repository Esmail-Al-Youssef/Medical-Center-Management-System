"""تصدير CSV آمن لقوائم النظام (يُفتح في Excel بالعربية: UTF-8 مع BOM).

- لا مكتبات جديدة (csv القياسية). ملف Excel الأصلي (.xlsx) يحتاج openpyxl وهو غير مثبّت؛ CSV يكفي لـ Excel.
- حماية «حقن الصيغ»: أي خلية نصية تبدأ بـ = + - @ أو Tab/CR تُسبق بفاصلة عليا.
- التصدير يُسجَّل في AuditLog (من، ماذا، كم صفاً) دون محتوى البيانات.
"""
import csv
import logging

from django.http import HttpResponse
from django.utils import timezone

logger = logging.getLogger(__name__)

EXPORT_LIMIT = 10000
_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in _DANGEROUS:
        return "'" + text
    return text


def csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}-{timezone.localdate():%Y%m%d}.csv"'
    response["Cache-Control"] = "no-store"
    response.write("﻿")
    writer = csv.writer(response)
    writer.writerow([safe_cell(h) for h in header])
    for row in rows:
        writer.writerow([safe_cell(cell) for cell in row])
    return response


def xlsx_response(filename, header, rows):
    from .xlsx import build_xlsx

    response = HttpResponse(
        build_xlsx(header, rows, filename),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}-{timezone.localdate():%Y%m%d}.xlsx"'
    response["Cache-Control"] = "no-store"
    return response


def log_export(request, model_name, count, export_format="csv"):
    """يسجّل عملية التصدير في AuditLog؛ فشل التسجيل لا يمنع التصدير."""
    try:
        from medical_records.models import AuditLog

        ip = request.META.get("REMOTE_ADDR") or None
        AuditLog.objects.create(
            model_name=model_name, object_id="export", action=AuditLog.Action.VIEW,
            performed_by=request.user, ip_address=ip, details=f"{export_format.upper()} export: {count} rows",
        )
    except Exception:  # noqa: BLE001
        logger.exception("Failed to log export")


class CsvExportMixin:
    """ضعه قبل بقية الـ mixins/ListView. عند ?export=csv يُصدَّر الاستعلام المفلتر نفسه (بلا ترقيم، حتى EXPORT_LIMIT).

    الصلاحيات تُفحص في dispatch() قبل get()، فلا يتجاوزها التصدير.
    الفئة تعرّف: export_filename، export_model_name، export_columns = [(العنوان، callable(obj))].
    """

    export_filename = "export"
    export_model_name = ""
    export_columns = ()
    export_select_related = ()

    def get(self, request, *args, **kwargs):
        export_format = request.GET.get("export")
        if export_format in ("csv", "xlsx") and self.export_columns:
            rows = []
            queryset = self.get_queryset()
            if self.export_select_related:
                queryset = queryset.select_related(*self.export_select_related)
            for obj in queryset[:EXPORT_LIMIT]:
                rows.append([getter(obj) for _header, getter in self.export_columns])
            log_export(request, self.export_model_name or self.export_filename, len(rows), export_format)
            header = [str(h) for h, _g in self.export_columns]
            if export_format == "xlsx":
                return xlsx_response(self.export_filename, header, rows)
            return csv_response(self.export_filename, header, rows)
        return super().get(request, *args, **kwargs)
