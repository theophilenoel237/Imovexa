from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from apps.accounts.permissions import hod_required
from apps.core.notifications import deliver_notification_email
from apps.core.network import get_client_ip
from apps.core.rate_limit import is_rate_limited, rate_limit_key, record_rate_limit_attempt
from .forms import ContactForm
from .models import ActivityLog, SupportRequest
from apps.accounts.permissions import support_staff_required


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
        client_ip = get_client_ip(request) or 'unknown'
        contact_key = rate_limit_key('public-contact', client_ip)
        if is_rate_limited(contact_key, 5):
            return HttpResponse(
                _("Too many messages have been sent from this connection. Please try again later."),
                status=429,
            )
        record_rate_limit_attempt(contact_key, 10 * 60)

        form = ContactForm(request.POST)
        if form.is_valid():
            contact = form.cleaned_data
            support_request = SupportRequest.objects.create(
                name=contact['name'],
                email=contact.get('email') or '',
                phone=contact.get('phone') or '',
                subject=contact['subject'],
                message=contact['message'],
            )
            body = _(
                "A new message was submitted through the Imovexa contact form.\n\n"
                "Reference: %(reference)s\nName: %(name)s\nEmail: %(email)s\nPhone: %(phone)s\n\n"
                "Message:\n%(message)s"
            ) % {
                'reference': support_request.reference,
                'name': contact['name'],
                'email': contact.get('email') or _("Not provided"),
                'phone': contact.get('phone') or _("Not provided"),
                'message': contact['message'],
            }
            delivered = deliver_notification_email(
                subject=_("Imovexa contact request: %(subject)s") % {'subject': contact['subject']},
                body=body,
                recipients=[settings.IMOVEXA_SUPPORT_EMAIL],
                reply_to=contact.get('email') or None,
            )
            support_request.support_delivery_failed = not delivered
            support_request.save(update_fields=['support_delivery_failed', 'updated_at'])
            if delivered:
                messages.success(request, _("Thank you for contacting Imovexa. Your message has been sent to our support team."))
                if contact.get('email'):
                    acknowledgement = _(
                        "Hello %(name)s,\n\n"
                        "We received your message about \"%(subject)s\". "
                        "Our support team will get back to you as soon as possible."
                    ) % {
                        'name': contact['name'],
                        'subject': contact['subject'],
                    }
                    if not deliver_notification_email(
                        subject=_("We received your Imovexa support request"),
                        body=acknowledgement,
                        recipients=[contact['email']],
                        reply_to=settings.IMOVEXA_SUPPORT_EMAIL,
                    ):
                        support_request.support_delivery_failed = False
                        support_request.save(update_fields=['support_delivery_failed', 'updated_at'])
                        messages.warning(
                            request,
                            _("Your message was delivered to support, but we could not send an email confirmation."),
                        )
                    else:
                        support_request.customer_acknowledgement_sent = True
                        support_request.save(update_fields=['customer_acknowledgement_sent', 'updated_at'])
                return redirect('core:contact')

            form.add_error(
                None,
                _("We could not deliver your message right now. Please try again or contact support directly."),
            )
            return render(request, 'core/contact.html', {'form': form}, status=503)
    else:
        form = ContactForm()
    return render(request, 'core/contact.html', {'form': form})


@support_staff_required
def support_request_detail_view(request, request_id):
    support_request = get_object_or_404(SupportRequest, id=request_id)
    if (
        support_request.assigned_to
        and support_request.assigned_to != request.user
    ):
        raise PermissionDenied("This support request is assigned to another staff member.")

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'assign':
            support_request.assigned_to = request.user
            support_request.status = SupportRequest.Status.IN_PROGRESS
            support_request.save(update_fields=['assigned_to', 'status', 'updated_at'])
            messages.success(request, _("Support request assigned to you."))
        elif action == 'resolve':
            support_request.status = SupportRequest.Status.RESOLVED
            support_request.save(update_fields=['status', 'updated_at'])
            messages.success(request, _("Support request marked as resolved."))
        elif action == 'close':
            support_request.status = SupportRequest.Status.CLOSED
            support_request.save(update_fields=['status', 'updated_at'])
            messages.success(request, _("Support request closed."))
        return redirect('core:support_request_detail', request_id=support_request.id)

    return render(request, 'staff/support_request_detail.html', {
        'support_request': support_request,
    })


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
