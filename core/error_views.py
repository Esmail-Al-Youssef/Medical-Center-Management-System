from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.utils.translation import get_language, get_language_bidi


def server_error(request):
    """Render a standalone 500 page without context processors."""
    context = {
        "LANGUAGE_CODE": get_language() or "ar",
        "LANGUAGE_BIDI": get_language_bidi(),
        "csrf_token": get_token(request),
        "next_path": "/",
    }
    return HttpResponse(render_to_string("500.html", context), status=500)
