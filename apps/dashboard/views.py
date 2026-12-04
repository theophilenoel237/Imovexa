from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q, Sum
from apps.accounts.models import CustomUser
from apps.accounts.permissions import hod_required, coordinator_required, support_staff_required
from apps.catalog.models import Listing, Category
from apps.inquiries.models import Inquiry, Appointment, CustomerRating
from apps.catalog.models import MarketplaceAnalyticsEvent
from apps.core.models import ActivityLog, SupportRequest


@login_required
def dashboard_home_view(request):
    """Redirects to the proper role-specific dashboard."""
    if request.user.is_hod:
        return redirect('dashboard:hod_dashboard')
    elif request.user.is_coordinator:
        return redirect('dashboard:coordinator_dashboard')
    elif (
        request.user.is_support_staff
        and request.user.is_active
        and request.user.status == CustomUser.Status.ACTIVE
    ):
        return redirect('dashboard:staff_dashboard')
    return redirect('catalog:home')


@hod_required
def hod_dashboard_view(request):
    """
    Head of Department (HOD) Mission Control:
    Real-time calculated KPIs, pending approvals, recent inquiries,
    unassigned messages, and recent audit activity.
    """
    # Coordinator metrics
    coordinators_total = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR).count()
    coordinators_pending = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.PENDING_APPROVAL).count()
    coordinators_active = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.ACTIVE).count()

    # Listing metrics
    listings_total = Listing.objects.count()
    listings_available = Listing.objects.filter(status=Listing.Status.AVAILABLE).count()
    listings_rented = Listing.objects.filter(status=Listing.Status.RENTED).count()
    listings_sold = Listing.objects.filter(status=Listing.Status.SOLD).count()
    listings_reserved = Listing.objects.filter(status=Listing.Status.RESERVED).count()

    # Inquiry metrics
    inquiries_total = Inquiry.objects.count()
    inquiries_unassigned = Inquiry.objects.filter(assigned_to__isnull=True, status=Inquiry.Status.NEW).count()
    inquiries_in_progress = Inquiry.objects.filter(status=Inquiry.Status.IN_PROGRESS).count()

    # Appointments metrics
    appointments_pending = Appointment.objects.filter(status=Appointment.Status.REQUESTED).count()
    appointments_confirmed = Appointment.objects.filter(status=Appointment.Status.CONFIRMED).count()
    marketplace_views = MarketplaceAnalyticsEvent.objects.filter(
        event_type=MarketplaceAnalyticsEvent.EventType.LISTING_VIEW
    ).count()
    marketplace_searches = MarketplaceAnalyticsEvent.objects.filter(
        event_type=MarketplaceAnalyticsEvent.EventType.SEARCH
    ).count()
    marketplace_favorites = MarketplaceAnalyticsEvent.objects.filter(
        event_type=MarketplaceAnalyticsEvent.EventType.FAVORITE
    ).count()

    # Quick action lists
    pending_coordinators = CustomUser.objects.filter(
        role=CustomUser.Role.COORDINATOR,
        status=CustomUser.Status.PENDING_APPROVAL
    ).order_by('-created_at')[:5]

    urgent_inquiries = Inquiry.objects.filter(
        assigned_to__isnull=True,
        status=Inquiry.Status.NEW
    ).select_related('listing').order_by('-created_at')[:6]

    recent_listings = Listing.objects.select_related('coordinator', 'category', 'location').order_by('-created_at')[:6]
    recent_activity = ActivityLog.objects.select_related('actor').order_by('-created_at')[:8]
    ratings = CustomerRating.objects.filter(
        submitted_at__isnull=False,
    ).select_related('agent', 'inquiry', 'inquiry__listing').order_by('-submitted_at')
    rating_metrics = ratings.aggregate(total=Count('id'), average=Avg('score'))
    agent_ratings_summary = (
        ratings.filter(agent__isnull=False)
        .values('agent__id', 'agent__full_name', 'agent__role')
        .annotate(average=Avg('score'), total=Count('id'))
        .order_by('-average', '-total')
    )
    pending_sale_reviews_count = Listing.objects.filter(
        listing_type=Listing.TransactionType.SALE,
        sale_review_status__in=[Listing.SaleReviewStatus.PENDING, Listing.SaleReviewStatus.REJECTED],
    ).count()

    return render(request, 'hod/dashboard.html', {
        'coordinators_total': coordinators_total,
        'coordinators_pending': coordinators_pending,
        'coordinators_active': coordinators_active,
        'listings_total': listings_total,
        'listings_available': listings_available,
        'listings_rented': listings_rented,
        'listings_sold': listings_sold,
        'listings_reserved': listings_reserved,
        'inquiries_total': inquiries_total,
        'inquiries_unassigned': inquiries_unassigned,
        'inquiries_in_progress': inquiries_in_progress,
        'appointments_pending': appointments_pending,
        'appointments_confirmed': appointments_confirmed,
        'pending_coordinators': pending_coordinators,
        'urgent_inquiries': urgent_inquiries,
        'recent_listings': recent_listings,
        'recent_activity': recent_activity,
        'ratings': ratings[:8],
        'ratings_total': rating_metrics['total'],
        'ratings_average': rating_metrics['average'] or 0,
        'agent_ratings_summary': agent_ratings_summary[:10],
        'pending_sale_reviews_count': pending_sale_reviews_count,
        'marketplace_views': marketplace_views,
        'marketplace_searches': marketplace_searches,
        'marketplace_favorites': marketplace_favorites,
    })


@coordinator_required
def coordinator_dashboard_view(request):
    """
    Coordinator Personal Dashboard:
    Metrics strictly scoped to the logged-in coordinator's listings and inquiries.
    """
    my_listings = Listing.objects.filter(coordinator=request.user)

    total_listings = my_listings.count()
    available_listings = my_listings.filter(status=Listing.Status.AVAILABLE).count()
    rented_listings = my_listings.filter(status=Listing.Status.RENTED).count()
    sold_listings = my_listings.filter(status=Listing.Status.SOLD).count()
    draft_listings = my_listings.filter(status=Listing.Status.DRAFT).count()
    total_views = my_listings.aggregate(views=Sum('views_count'))['views'] or 0

    # Assigned inquiries for this coordinator
    my_inquiries = Inquiry.objects.filter(assigned_to=request.user).select_related('listing').order_by('-created_at')
    active_inquiries_count = my_inquiries.filter(status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]).count()

    # Inquiries submitted directly on coordinator's listings
    inquiries_on_my_listings_count = Inquiry.objects.filter(listing__coordinator=request.user).count()
    pending_customer_messages = Inquiry.objects.filter(
        listing__coordinator=request.user,
        status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS],
    ).count()
    if not request.user.can_manage_listings:
        my_inquiries = Inquiry.objects.none()
        active_inquiries_count = 0

    views_by_category = (
        my_listings.values('category__name', 'category__name_fr')
        .annotate(views=Sum('views_count'), listings_count=Count('id'))
        .order_by('-views')
    )
    recent_listings = my_listings.select_related('category', 'location').prefetch_related('images').order_by('-views_count', '-created_at')[:10]
    recent_inquiries = my_inquiries[:5]

    return render(request, 'coordinator/dashboard.html', {
        'total_listings': total_listings,
        'available_listings': available_listings,
        'rented_listings': rented_listings,
        'sold_listings': sold_listings,
        'draft_listings': draft_listings,
        'total_views': total_views,
        'views_by_category': views_by_category,
        'active_inquiries_count': active_inquiries_count,
        'inquiries_on_my_listings_count': inquiries_on_my_listings_count,
        'recent_listings': recent_listings,
        'recent_inquiries': recent_inquiries,
        'subscription_active': request.user.can_manage_listings,
        'subscription_label': request.user.subscription_label,
        'listing_limit': request.user.listing_limit,
        'access_ends_at': request.user.access_ends_at,
        'pending_customer_messages': pending_customer_messages if not request.user.can_manage_listings else 0,
    })


@support_staff_required
def staff_dashboard_view(request):
    """Support staff workspace scoped to inquiries assigned to the current user."""
    my_inquiries = Inquiry.objects.filter(assigned_to=request.user).select_related('listing')
    open_inquiries = my_inquiries.filter(
        status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]
    )
    appointments = (
        Appointment.objects.filter(inquiry__assigned_to=request.user)
        .exclude(status__in=[Appointment.Status.COMPLETED, Appointment.Status.CANCELLED])
        .select_related('inquiry', 'listing')
        .order_by('requested_date', 'created_at')[:6]
    )
    open_support_request_queryset = SupportRequest.objects.filter(
        Q(assigned_to=request.user) | Q(status=SupportRequest.Status.NEW)
    ).distinct()
    support_requests = open_support_request_queryset.order_by('-created_at')[:8]

    return render(request, 'staff/dashboard.html', {
        'assigned_inquiries_count': my_inquiries.count(),
        'open_inquiries_count': open_inquiries.count(),
        'appointments_needing_attention': my_inquiries.filter(
            appointment__status__in=[Appointment.Status.REQUESTED, Appointment.Status.RESCHEDULED]
        ).count(),
        'recent_inquiries': my_inquiries.order_by('-updated_at')[:8],
        'appointments': appointments,
        'support_requests': support_requests,
        'open_support_requests_count': open_support_request_queryset.filter(
            status__in=[
                SupportRequest.Status.NEW,
                SupportRequest.Status.IN_PROGRESS,
            ]
        ).count(),
    })
