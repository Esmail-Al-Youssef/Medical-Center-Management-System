"""فحص الصحة للمراقبة وDocker: /healthz/ (حيّ) و/readyz/ (جاهز: قاعدة البيانات والكاش)."""
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@require_GET
@never_cache
def healthz(request):
    return JsonResponse({"status": "ok"})


@require_GET
@never_cache
def readyz(request):
    checks, ok = {}, True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001 - نُخفي التفاصيل عن العموم
        checks["database"] = "fail"
        ok = False
    try:
        cache.set("mcms-ready", "1", 10)
        checks["cache"] = "ok" if cache.get("mcms-ready") == "1" else "fail"
        ok = ok and checks["cache"] == "ok"
    except Exception:  # noqa: BLE001
        checks["cache"] = "fail"
        ok = False
    return JsonResponse({"status": "ok" if ok else "fail", "checks": checks}, status=200 if ok else 503)
