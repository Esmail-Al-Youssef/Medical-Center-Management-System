"""عرض شعار المركز (عام عمداً: يظهر في صفحة الدخول والمطبوعات؛ ليس بيانات مريض)."""
from django.http import FileResponse, Http404

from .models import ClinicProfile

CONTENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def clinic_logo(request):
    import os
    from django.db.models import Q

    from .branches import NoHospitalContext, main_branch

    def default_branch(hospital=None):
        try:
            return main_branch(hospital or getattr(request, "hospital", None))
        except NoHospitalContext:
            from .models import Branch

            return Branch.objects.filter(is_main=True).order_by("pk").first()  # شعار عام لصفحة الدخول

    try:
        branch_id = int(request.GET.get("b", ""))
    except ValueError:
        branch_id = getattr(default_branch(), "pk", 0)
    main_id = getattr(default_branch(), "pk", 0)
    query = Q(branch_id=branch_id)
    if branch_id == main_id:
        query |= Q(branch__isnull=True)
    obj = ClinicProfile.objects.filter(query).order_by("-branch_id").first()
    if not obj or not obj.logo:
        raise Http404
    ext = os.path.splitext(obj.logo.name)[1].lower()
    if ext not in CONTENT_TYPES:
        raise Http404
    try:
        response = FileResponse(obj.logo.open("rb"), content_type=CONTENT_TYPES[ext])
    except FileNotFoundError as exc:
        raise Http404 from exc
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "public, max-age=300"
    return response
