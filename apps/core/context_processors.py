from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.utils.translation import gettext_lazy as _


def imovexa_global_context(request):
    """
    Context processor providing global variables and badge notification counters.
    """
    lang = getattr(request, 'LANGUAGE_CODE', 'en')
    if lang:
        lang = lang[:2]

    resolver_match = getattr(request, 'resolver_match', None)
    app_name = getattr(resolver_match, 'app_name', '') if resolver_match else ''
    url_name = getattr(resolver_match, 'url_name', '') if resolver_match else ''
    dashboard_url_names = {
        'hod_coordinators_list', 'hod_coordinator_detail', 'hod_accounts_list',
        'hod_account_detail', 'hod_subscriptions', 'hod_communications_list',
        'coordinator_communication', 'my_communication', 'subscriptions', 'profile',
        'coordinator_listings', 'coordinator_listing_create', 'coordinator_listing_edit',
        'coordinator_listing_delete', 'coordinator_listing_status',
        'hod_all_listings', 'hod_listing_feature_toggle', 'hod_listing_review',
        'hod_listing_document', 'hod_categories', 'hod_category_create', 'hod_category_edit',
        'hod_inbox', 'coordinator_inbox', 'inquiry_thread', 'audit_logs',
    }
    is_dashboard_page = app_name == 'dashboard' or url_name in dashboard_url_names

    context = {
        'SITE_NAME': 'Imovexa',
        'SITE_TAGLINE': _('Find Properties & Vehicles Near You Without Traveling'),
        'SUPPORT_EMAIL': getattr(settings, 'IMOVEXA_SUPPORT_EMAIL', 'support@imovexa.cm'),
        'DEFAULT_CURRENCY': getattr(settings, 'DEFAULT_CURRENCY', 'FCFA'),
        'CURRENT_LANGUAGE': lang,
        'LANGUAGES': getattr(settings, 'LANGUAGES', [('en', 'English'), ('fr', 'French')]),
        'is_dashboard_page': is_dashboard_page,
        'pending_coordinators_count': 0,
        'unassigned_inquiries_count': 0,
        'pending_sale_reviews_count': 0,
        'pending_subscriptions_count': 0,
        'my_inquiries_count': 0,
        'global_categories': [],
    }

    try:
        if request.user.is_authenticated:
            if request.user.is_hod:
                from apps.accounts.models import CustomUser, PlanSubscription
                from apps.catalog.models import Listing
                from apps.inquiries.models import Inquiry

                context['pending_coordinators_count'] = CustomUser.objects.filter(
                    role=CustomUser.Role.COORDINATOR,
                    status=CustomUser.Status.PENDING_APPROVAL
                ).count()

                context['unassigned_inquiries_count'] = Inquiry.objects.filter(
                    assigned_to__isnull=True,
                    status=Inquiry.Status.NEW
                ).count()

                context['pending_sale_reviews_count'] = Listing.objects.filter(
                    listing_type=Listing.TransactionType.SALE,
                    sale_review_status__in=[Listing.SaleReviewStatus.PENDING, Listing.SaleReviewStatus.REJECTED],
                ).count()

                context['pending_subscriptions_count'] = PlanSubscription.objects.filter(
                    status=PlanSubscription.Status.PENDING,
                ).count()
            elif request.user.is_coordinator:
                from apps.inquiries.models import Inquiry
                context['my_inquiries_count'] = Inquiry.objects.filter(
                    assigned_to=request.user,
                    status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]
                ).count()
            elif request.user.is_support_staff:
                from apps.inquiries.models import Inquiry
                context['my_inquiries_count'] = Inquiry.objects.filter(
                    assigned_to=request.user,
                    status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]
                ).count()

        # Load active categories for navigation
        from apps.catalog.models import Category
        context['global_categories'] = Category.objects.filter(is_active=True).prefetch_related('subcategories')[:8]

    except (OperationalError, ProgrammingError, Exception):
        # Database might not be migrated yet
        pass

    return context
