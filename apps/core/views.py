from django.shortcuts import render
from django.contrib import messages
from apps.accounts.permissions import hod_required
from .models import ActivityLog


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
