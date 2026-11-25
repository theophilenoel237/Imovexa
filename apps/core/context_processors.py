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

    context = {
        'SITE_NAME': 'Imovexa',
        'SITE_TAGLINE': _('Find Properties & Vehicles Near You Without Traveling'),
        'DEFAULT_CURRENCY': getattr(settings, 'DEFAULT_CURRENCY', 'FCFA'),
        'CURRENT_LANGUAGE': lang,
        'LANGUAGES': getattr(settings, 'LANGUAGES', [('en', 'English'), ('fr', 'French')]),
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

        # Load active categories for navigation
        from apps.catalog.models import Category
        context['global_categories'] = Category.objects.filter(is_active=True).prefetch_related('subcategories')[:8]

    except (OperationalError, ProgrammingError, Exception):
        # Database might not be migrated yet
        pass

    return context
