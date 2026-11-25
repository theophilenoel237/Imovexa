from django.shortcuts import render
from django.contrib import messages
from django.conf import settings
from django.http import HttpResponseRedirect
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from apps.accounts.permissions import hod_required
from .models import ActivityLog


@never_cache
def set_language_view(request, lang_code):
    """
    Switch the active UI language (English <-> French), persist it in the
    language cookie and session, and redirect cleanly back to the current page.
    """
    valid_langs = [code for code, _ in getattr(settings, 'LANGUAGES', [])]
    if lang_code in valid_langs:
        translation.activate(lang_code)
        if hasattr(request, 'session'):
            request.session[settings.LANGUAGE_COOKIE_NAME] = lang_code
            request.session['_language'] = lang_code

    next_url = (
        request.POST.get('next')
        or request.GET.get('next')
        or request.META.get('HTTP_REFERER')
        or '/'
    )
    if not url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ) or '/set-language/' in next_url:
        next_url = '/'

    response = HttpResponseRedirect(next_url)

    if lang_code in valid_langs:
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            lang_code,
            max_age=getattr(settings, 'LANGUAGE_COOKIE_AGE', None) or 365 * 24 * 60 * 60,
            path=getattr(settings, 'LANGUAGE_COOKIE_PATH', '/'),
            domain=getattr(settings, 'LANGUAGE_COOKIE_DOMAIN', None),
            secure=getattr(settings, 'LANGUAGE_COOKIE_SECURE', False),
            httponly=getattr(settings, 'LANGUAGE_COOKIE_HTTPONLY', False),
            samesite=getattr(settings, 'LANGUAGE_COOKIE_SAMESITE', None) or 'Lax',
        )
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    return response


def about_view(request):
    """About Imovexa platform information."""
    return render(request, 'core/about.html')


def faq_view(request):
    """Frequently Asked Questions."""
    return render(request, 'core/faq.html')


def contact_view(request):
    """Platform Contact and Support Information."""
    if request.method == 'POST':
        messages.success(request, "Thank you for reaching out! Our team will contact you shortly.")
    return render(request, 'core/contact.html')


def terms_view(request):
    """Terms of Service and Privacy Policy."""
    return render(request, 'core/terms.html')


@hod_required
def audit_logs_view(request):
    """HOD view: Central audit activity logs."""
    action_filter = request.GET.get('action', '')
    logs = ActivityLog.objects.select_related('actor').all()
    if action_filter:
        logs = logs.filter(action__icontains=action_filter)
    logs = logs[:100]

    return render(request, 'hod/audit_logs.html', {
        'logs': logs,
        'action_filter': action_filter,
    })
