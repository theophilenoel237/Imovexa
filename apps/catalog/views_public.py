from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Q, F
from django.core.paginator import Paginator
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
import hashlib
from urllib.parse import urlencode
from django.urls import reverse
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.conf import settings
import math
import hmac

from apps.accounts.models import CustomUser
from .models import (
    Listing, Category, SubCategory, Location, ListingFavorite,
    SavedSearch, MarketplaceAnalyticsEvent,
)
from apps.inquiries.forms import PublicInquiryForm
from apps.inquiries.models import Inquiry, Appointment
from apps.core.models import ActivityLog
from apps.core.notifications import deliver_notification_email
from apps.core.network import get_client_ip, safe_internal_redirect
from apps.core.rate_limit import is_rate_limited, rate_limit_key, record_rate_limit_attempt


PUBLIC_LISTING_FILTER = (
    Q(status__in=[Listing.Status.AVAILABLE, Listing.Status.RESERVED]) &
    (~Q(listing_type=Listing.TransactionType.SALE) |
     Q(sale_review_status=Listing.SaleReviewStatus.APPROVED))
)


def _analytics_ip_hash(request):
    client_ip = get_client_ip(request) or 'unknown'
    return hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        client_ip.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()


def home_view(request):
    """
    Public homepage:
    - Hero search by Location (Quarter/City), Category, Type, and Price.
    - Featured listings.
    - Recent available listings.
    - Popular neighborhoods (e.g., Chirak, Bonapriso, Akwa, Bastos).
    - Platform metrics.
    """
    featured_listings = Listing.objects.filter(
        PUBLIC_LISTING_FILTER,
        status=Listing.Status.AVAILABLE,
        is_featured=True
    ).select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images')[:6]

    recent_listings = Listing.objects.filter(
        PUBLIC_LISTING_FILTER,
        status=Listing.Status.AVAILABLE
    ).select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images')[:9]

    categories = Category.objects.filter(is_active=True).prefetch_related('subcategories')
    subcategories = SubCategory.objects.filter(
        is_active=True,
        category__is_active=True,
    ).select_related('category').order_by('category__name', 'name')

    # Popular quarters / neighborhoods with available listings count
    popular_quarters = [
        {'name': 'Chirak', 'city': 'Douala', 'count': Listing.objects.filter(PUBLIC_LISTING_FILTER, status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Chirak').count()},
        {'name': 'Bonapriso', 'city': 'Douala', 'count': Listing.objects.filter(PUBLIC_LISTING_FILTER, status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Bonapriso').count()},
        {'name': 'Akwa', 'city': 'Douala', 'count': Listing.objects.filter(PUBLIC_LISTING_FILTER, status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Akwa').count()},
        {'name': 'Bastos', 'city': 'Yaoundé', 'count': Listing.objects.filter(PUBLIC_LISTING_FILTER, status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Bastos').count()},
    ]

    total_available_properties = Listing.objects.filter(PUBLIC_LISTING_FILTER, status=Listing.Status.AVAILABLE).count()

    return render(request, 'public/home.html', {
        'featured_listings': featured_listings,
        'recent_listings': recent_listings,
        'categories': categories,
        'subcategories': subcategories,
        'popular_quarters': popular_quarters,
        'total_available_properties': total_available_properties,
    })


BILINGUAL_KEYWORD_MAP = {
    # French -> English synonyms & related concepts
    'maison': ['house', 'villa', 'residential'],
    'maisons': ['house', 'villa', 'residential'],
    'chambre': ['bedroom', 'room', 'chambres'],
    'chambres': ['bedroom', 'bedrooms', 'room'],
    'douche': ['bathroom', 'bathrooms'],
    'douches': ['bathroom', 'bathrooms'],
    'salon': ['living room', 'living'],
    'salons': ['living room', 'living'],
    'appartement': ['apartment', 'flat', 'studio'],
    'appartements': ['apartment', 'flat', 'studio'],
    'terrain': ['land', 'plot', 'titled'],
    'terrains': ['land', 'plot', 'titled'],
    'parcelle': ['plot', 'land'],
    'parcelles': ['plot', 'land'],
    'titre': ['title', 'titled', 'foncier'],
    'titré': ['titled', 'title', 'foncier'],
    'titree': ['titled', 'title'],
    'titrée': ['titled', 'title'],
    'voiture': ['car', 'vehicle', 'auto', 'toyota', 'rav4', 'suv'],
    'voitures': ['car', 'vehicle', 'auto', 'toyota', 'rav4', 'suv'],
    'vehicule': ['vehicle', 'car', 'auto'],
    'véhicule': ['vehicle', 'car', 'auto'],
    'véhicules': ['vehicle', 'car', 'auto'],
    'vehicules': ['vehicle', 'car', 'auto'],
    'auto': ['automobile', 'car', 'vehicle'],
    'automatique': ['automatic'],
    'manuelle': ['manual'],
    'essence': ['petrol'],
    'gasoil': ['diesel'],
    'louer': ['rent', 'for rent'],
    'location': ['rent', 'for rent'],
    'vendre': ['sale', 'for sale'],
    'vente': ['sale', 'for sale'],
    'meuble': ['furnished'],
    'meublé': ['furnished'],
    'meublee': ['furnished'],
    'meublée': ['furnished'],
    'bureau': ['office'],
    'bureaux': ['office'],
    'boutique': ['shop'],
    'magasin': ['shop', 'store'],
    'entrepot': ['warehouse'],
    'entrepôt': ['warehouse'],
    'forage': ['borehole', 'water'],
    'parking': ['garage', 'parking'],

    # English -> French synonyms
    'house': ['maison', 'villa'],
    'houses': ['maisons', 'villas'],
    'apartment': ['appartement', 'studio'],
    'apartments': ['appartements', 'studios'],
    'bedroom': ['chambre', 'chambres'],
    'bedrooms': ['chambres', 'chambre'],
    'car': ['voiture', 'véhicule', 'auto'],
    'cars': ['voitures', 'véhicules', 'autos'],
    'vehicle': ['véhicule', 'voiture'],
    'vehicles': ['véhicules', 'voitures'],
    'land': ['terrain', 'parcelle'],
    'plot': ['parcelle', 'terrain'],
    'plots': ['parcelles', 'terrains'],
    'rent': ['louer', 'location'],
    'sale': ['vente', 'vendre'],
    'furnished': ['meublé', 'meuble'],
    'commercial': ['commercial', 'boutique', 'bureau'],
}


def search_view(request):
    """
    Public search and filtering engine.
    Supports location-based search (Quarter like Chirak, City, Landmark),
    Category, Type (Rent/Sale), Price bounds, Bedrooms, and Ordering.
    Supports full bilingual English and French keywords seamlessly.
    """
    # Base queryset: only publicly visible listings (AVAILABLE or RESERVED)
    queryset = Listing.objects.filter(
        PUBLIC_LISTING_FILTER
    ).select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images')

    # Get query params
    q = request.GET.get('q', '').strip()
    location_query = request.GET.get('location', '').strip()
    city = request.GET.get('city', '').strip()
    category_slug = request.GET.get('category', '').strip()
    subcategory_slug = request.GET.get('subcategory', '').strip()
    listing_type = request.GET.get('type', '').strip()
    min_price = request.GET.get('min_price', '').strip()
    max_price = request.GET.get('max_price', '').strip()
    bedrooms = request.GET.get('bedrooms', '').strip()
    bathrooms = request.GET.get('bathrooms', '').strip()
    furnished = request.GET.get('furnished', '').strip()
    parking = request.GET.get('parking', '').strip()
    surface_min = request.GET.get('surface_min', '').strip()
    make = request.GET.get('make', '').strip()
    model = request.GET.get('model', '').strip()
    year_min = request.GET.get('year_min', '').strip()
    year_max = request.GET.get('year_max', '').strip()
    mileage_max = request.GET.get('mileage_max', '').strip()
    transmission = request.GET.get('transmission', '').strip()
    fuel_type = request.GET.get('fuel_type', '').strip()
    vehicle_color = request.GET.get('vehicle_color', '').strip()
    verified = request.GET.get('verified', '').strip()
    latitude = request.GET.get('lat', '').strip()
    longitude = request.GET.get('lng', '').strip()
    radius_km = request.GET.get('radius', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    # Apply bilingual query filter
    if q:
        query_filter = (
            Q(title__icontains=q) |
            Q(title_fr__icontains=q) |
            Q(description__icontains=q) |
            Q(description_fr__icontains=q) |
            Q(reference_code__icontains=q) |
            Q(category__name__icontains=q) |
            Q(category__name_fr__icontains=q) |
            Q(subcategory__name__icontains=q) |
            Q(subcategory__name_fr__icontains=q) |
            Q(vehicle_make__icontains=q) |
            Q(vehicle_model__icontains=q) |
            Q(location__quarter_or_neighborhood__icontains=q) |
            Q(location__nearby_landmark__icontains=q) |
            Q(location__city__icontains=q)
        )
        # Expand synonyms and transaction types for words in the query
        words = q.lower().split()
        for w in words:
            if w in ['vente', 'vendre', 'sale']:
                query_filter |= Q(listing_type='SALE')
            elif w in ['location', 'louer', 'rent']:
                query_filter |= Q(listing_type='RENT')

            synonyms = BILINGUAL_KEYWORD_MAP.get(w, [])
            for syn in synonyms:
                if syn in ['sale', 'for sale']:
                    query_filter |= Q(listing_type='SALE')
                elif syn in ['rent', 'for rent']:
                    query_filter |= Q(listing_type='RENT')

                query_filter |= (
                    Q(title__icontains=syn) |
                    Q(title_fr__icontains=syn) |
                    Q(description__icontains=syn) |
                    Q(description_fr__icontains=syn) |
                    Q(category__name__icontains=syn) |
                    Q(category__name_fr__icontains=syn) |
                    Q(subcategory__name__icontains=syn) |
                    Q(subcategory__name_fr__icontains=syn)
                )
        queryset = queryset.filter(query_filter)

    if location_query:
        queryset = queryset.filter(
            Q(location__quarter_or_neighborhood__icontains=location_query) |
            Q(location__nearby_landmark__icontains=location_query) |
            Q(location__city__icontains=location_query)
        )

    if city:
        queryset = queryset.filter(location__city__iexact=city)

    if category_slug:
        queryset = queryset.filter(category__slug=category_slug)

    if subcategory_slug:
        queryset = queryset.filter(subcategory__slug=subcategory_slug)

    if listing_type and listing_type in ['RENT', 'SALE', 'LEASE']:
        queryset = queryset.filter(listing_type=listing_type)

    if min_price:
        try:
            min_price_value = float(min_price)
            if min_price_value < 0:
                raise ValueError
            queryset = queryset.filter(price__gte=min_price_value)
        except ValueError:
            pass

    if max_price:
        try:
            max_price_value = float(max_price)
            if max_price_value < 0:
                raise ValueError
            queryset = queryset.filter(price__lte=max_price_value)
        except ValueError:
            pass

    try:
        if min_price and max_price and float(min_price) > float(max_price):
            queryset = queryset.none()
    except ValueError:
        pass

    if bedrooms:
        try:
            queryset = queryset.filter(bedrooms__gte=int(bedrooms))
        except ValueError:
            pass

    if bathrooms:
        try:
            queryset = queryset.filter(bathrooms__gte=int(bathrooms))
        except ValueError:
            pass
    if furnished == '1':
        queryset = queryset.filter(is_furnished=True)
    if parking == '1':
        queryset = queryset.filter(has_parking=True)
    if surface_min:
        try:
            queryset = queryset.filter(surface_area_sqm__gte=float(surface_min))
        except ValueError:
            pass

    if make:
        queryset = queryset.filter(vehicle_make__icontains=make)
    if model:
        queryset = queryset.filter(vehicle_model__icontains=model)
    if year_min:
        try:
            queryset = queryset.filter(vehicle_year__gte=int(year_min))
        except ValueError:
            pass
    if year_max:
        try:
            queryset = queryset.filter(vehicle_year__lte=int(year_max))
        except ValueError:
            pass
    if mileage_max:
        try:
            queryset = queryset.filter(mileage_km__lte=int(mileage_max))
        except ValueError:
            pass
    if transmission in dict(Listing.Transmission.choices):
        queryset = queryset.filter(transmission=transmission)
    if fuel_type in dict(Listing.FuelType.choices):
        queryset = queryset.filter(fuel_type=fuel_type)
    if vehicle_color:
        queryset = queryset.filter(vehicle_color__icontains=vehicle_color)
    if verified == '1':
        queryset = queryset.filter(verification_status=Listing.VerificationStatus.VERIFIED)

    distance_sort = False
    try:
        lat = float(latitude)
        lng = float(longitude)
        radius = float(radius_km or '25')
        if not (-90 <= lat <= 90 and -180 <= lng <= 180 and radius > 0):
            raise ValueError
        lat_delta = radius / 111.0
        lng_delta = radius / (111.320 * max(math.cos(math.radians(lat)), 0.01))
        queryset = queryset.filter(
            location__latitude__isnull=False,
            location__longitude__isnull=False,
            location__latitude__gte=lat - lat_delta,
            location__latitude__lte=lat + lat_delta,
            location__longitude__gte=lng - lng_delta,
            location__longitude__lte=lng + lng_delta,
        )
        distance_sort = True
    except (TypeError, ValueError):
        lat = lng = radius = None

    # Sorting
    if distance_sort:
        def haversine_km(listing):
            listing_lat = float(listing.location.latitude)
            listing_lng = float(listing.location.longitude)
            lat1, lng1 = math.radians(lat), math.radians(lng)
            lat2, lng2 = math.radians(listing_lat), math.radians(listing_lng)
            dlat = lat2 - lat1
            dlng = lng2 - lng1
            value = (
                math.sin(dlat / 2) ** 2
                + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
            )
            return 6371.0 * 2 * math.asin(math.sqrt(value))

        nearby = []
        for listing in queryset:
            distance = haversine_km(listing)
            if distance <= radius:
                nearby.append((distance, listing))
        nearby.sort(key=lambda item: item[0])
        queryset = [listing for _, listing in nearby]
        nearby_distances = {
            listing.id: distance
            for distance, listing in nearby
        }
        if sort_by == 'distance':
            distance_sort = True
    elif sort_by == 'price_low':
        queryset = queryset.order_by('price', '-created_at')
    elif sort_by == 'price_high':
        queryset = queryset.order_by('-price', '-created_at')
    elif sort_by == 'views':
        queryset = queryset.order_by('-views_count', '-created_at')
    else:  # newest
        queryset = queryset.order_by('-created_at')

    # Pagination: 12 per page
    paginator = Paginator(queryset, 12)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Context filters for UI
    categories = Category.objects.filter(is_active=True).prefetch_related('subcategories')
    subcategories = SubCategory.objects.filter(
        is_active=True,
        category__is_active=True,
    ).select_related('category').order_by('category__name', 'name')
    available_cities = Location.objects.values_list('city', flat=True).distinct().order_by('city')

    if request.GET:
        ip_hash = _analytics_ip_hash(request)
        MarketplaceAnalyticsEvent.objects.create(
            event_type=MarketplaceAnalyticsEvent.EventType.SEARCH,
            user=request.user if request.user.is_authenticated else None,
            ip_hash=ip_hash,
            path=request.get_full_path(),
            metadata={
                key: value for key, value in request.GET.items()
                if key not in ('page', 'lat', 'lng')
            },
        )

    return render(request, 'public/search.html', {
        'page_obj': page_obj,
        'total_results': paginator.count,
        'categories': categories,
        'subcategories': subcategories,
        'available_cities': available_cities,
        # Pass back query params to keep state in inputs
        'selected_q': q,
        'selected_location': location_query,
        'selected_city': city,
        'selected_category': category_slug,
        'selected_subcategory': subcategory_slug,
        'selected_type': listing_type,
        'selected_min_price': min_price,
        'selected_max_price': max_price,
        'selected_bedrooms': bedrooms,
        'selected_bathrooms': bathrooms,
        'selected_furnished': furnished,
        'selected_parking': parking,
        'selected_surface_min': surface_min,
        'selected_make': make,
        'selected_model': model,
        'selected_year_min': year_min,
        'selected_year_max': year_max,
        'selected_mileage_max': mileage_max,
        'selected_transmission': transmission,
        'selected_fuel_type': fuel_type,
        'selected_vehicle_color': vehicle_color,
        'selected_verified': verified,
        'selected_lat': latitude,
        'selected_lng': longitude,
        'selected_radius': radius_km,
        'selected_sort': sort_by,
        'nearby_distances': locals().get('nearby_distances', {}),
    })


def listing_detail_view(request, slug):
    """
    Public listing detail view:
    - Displays specifications, image gallery, location details, interactive map.
    - Handles direct customer inquiry and visit appointment request.
    """
    # Allow coordinators to preview their own drafts or allow public to view available/reserved
    if (
        request.user.is_authenticated
        and request.user.is_hod
        and request.user.is_active
        and request.user.status == CustomUser.Status.ACTIVE
    ):
        listing = get_object_or_404(
            Listing.objects.select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )
    elif (
        request.user.is_authenticated
        and request.user.is_coordinator
        and request.user.is_active
        and request.user.is_approved
        and request.user.status == CustomUser.Status.ACTIVE
    ):
        listing = get_object_or_404(
            Listing.objects.filter(Q(coordinator=request.user) | PUBLIC_LISTING_FILTER)
            .select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )
    else:
        listing = get_object_or_404(
            Listing.objects.filter(PUBLIC_LISTING_FILTER)
            .select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )

    if request.method == 'GET' and listing.coordinator_id != request.user.id and not (
        request.user.is_authenticated and request.user.is_hod
    ):
        Listing.objects.filter(id=listing.id).update(views_count=F('views_count') + 1)
        listing.refresh_from_db(fields=['views_count'])
        MarketplaceAnalyticsEvent.objects.create(
            event_type=MarketplaceAnalyticsEvent.EventType.LISTING_VIEW,
            listing=listing,
            user=request.user if request.user.is_authenticated else None,
            ip_hash=_analytics_ip_hash(request),
            path=request.get_full_path(),
        )

    # Similar listings in the same location / category
    similar_listings = Listing.objects.filter(
        PUBLIC_LISTING_FILTER,
        status=Listing.Status.AVAILABLE,
        category=listing.category
    ).exclude(id=listing.id).select_related('location')[:3]

    inquiry_form = PublicInquiryForm()

    if request.method == 'POST':
        client_ip = get_client_ip(request) or 'unknown'
        inquiry_key = rate_limit_key('public-inquiry', client_ip)
        if is_rate_limited(inquiry_key, 5):
            return HttpResponse(
                _("Too many inquiries have been sent from this connection. Please try again later."),
                status=429,
            )
        record_rate_limit_attempt(inquiry_key, 10 * 60)

        inquiry_form = PublicInquiryForm(request.POST)
        if inquiry_form.is_valid():
            inquiry = inquiry_form.save(commit=False)
            inquiry.listing = listing
            inquiry.status = Inquiry.Status.NEW
            inquiry.save()

            appointment = None
            if inquiry_form.cleaned_data.get('request_visit'):
                visit_date = inquiry_form.cleaned_data.get('visit_date')
                visit_time_slot = inquiry_form.cleaned_data.get('visit_time_slot')
                appointment = Appointment.objects.create(
                    inquiry=inquiry,
                    listing=listing,
                    requested_date=visit_date,
                    requested_time=visit_time_slot,
                    status=Appointment.Status.REQUESTED
                )

            ActivityLog.log(
                actor=request.user if request.user.is_authenticated else None,
                action='INQUIRY_SUBMITTED',
                details=f"Inquiry {inquiry.reference_number} submitted for {listing.reference_code} by {inquiry.customer_name}.",
                request=request
            )

            support_body = _(
                "A new customer inquiry was submitted.\n\n"
                "Reference: %(reference)s\nCustomer: %(name)s\nPhone: %(phone)s\n"
                "Email: %(email)s\nListing: %(listing)s (%(listing_reference)s)\n\n"
                "Message:\n%(message)s"
            ) % {
                'reference': inquiry.reference_number,
                'name': inquiry.customer_name,
                'phone': inquiry.customer_phone,
                'email': inquiry.customer_email or _("Not provided"),
                'listing': inquiry.display_listing_title,
                'listing_reference': inquiry.display_listing_reference,
                'message': inquiry.message,
            }
            if appointment:
                support_body += _(
                    "\n\nVisit requested for %(date)s during %(time)s."
                ) % {
                    'date': appointment.requested_date,
                    'time': appointment.requested_time,
                }
            if not deliver_notification_email(
                subject=_("New Imovexa inquiry %(reference)s") % {'reference': inquiry.reference_number},
                body=support_body,
                recipients=[settings.IMOVEXA_SUPPORT_EMAIL],
                reply_to=inquiry.customer_email or None,
            ):
                messages.warning(
                    request,
                    _("Your inquiry was saved, but the support team could not be notified by email. Please contact support directly if you need an immediate response."),
                )

            if inquiry.customer_email:
                acknowledgement = _(
                    "Hello %(name)s,\n\n"
                    "We received your inquiry %(reference)s about %(listing)s. "
                    "Our team will contact you soon.\n\n"
                    "Your message:\n%(message)s"
                ) % {
                    'name': inquiry.customer_name,
                    'reference': inquiry.reference_number,
                    'listing': inquiry.display_listing_title,
                    'message': inquiry.message,
                }
                if appointment:
                    acknowledgement += _(
                        "\n\nWe also recorded your visit request for %(date)s during %(time)s. "
                        "The team will contact you to confirm the appointment."
                    ) % {
                        'date': appointment.requested_date,
                        'time': appointment.requested_time,
                    }
                if not deliver_notification_email(
                    subject=_("We received your Imovexa inquiry %(reference)s") % {
                        'reference': inquiry.reference_number,
                    },
                    body=acknowledgement,
                    recipients=[inquiry.customer_email],
                    reply_to=settings.IMOVEXA_SUPPORT_EMAIL,
                ):
                    messages.warning(
                        request,
                        _("Your inquiry was saved, but we could not send an email confirmation. Our team will still follow up using your preferred contact channel."),
                    )

            messages.success(
                request,
                f"Thank you, {inquiry.customer_name}! Your inquiry has been registered. "
                "Our team will contact you very soon."
            )
            return redirect('catalog:listing_detail', slug=listing.slug)

    # Never publish exact map coordinates when the listing's location is private.
    loc = listing.location
    map_is_approximate = False
    if (
        not loc.is_exact_address_hidden
        and loc.latitude is not None
        and loc.longitude is not None
    ):
        map_lat = f"{float(loc.latitude):.6f}"
        map_lng = f"{float(loc.longitude):.6f}"
    else:
        map_is_approximate = True
        area_coords = {
            'chirak': (4.062000, 9.734000),
            'bonapriso': (4.027000, 9.702000),
            'akwa': (4.051000, 9.704000),
            'bastos': (3.890000, 11.515000),
            'yaound': (3.848000, 11.502100),
            'douala': (4.051100, 9.767900),
        }
        quarter_text = ((loc.quarter_or_neighborhood if loc else '') or '').lower()
        city_text = ((loc.city if loc else '') or '').lower()
        fallback = (4.051100, 9.767900)
        for key, coords in area_coords.items():
            if key in quarter_text or key in city_text:
                fallback = coords
                break
        map_lat = f"{fallback[0]:.6f}"
        map_lng = f"{fallback[1]:.6f}"

    return render(request, 'public/listing_detail.html', {
        'listing': listing,
        'similar_listings': similar_listings,
        'inquiry_form': inquiry_form,
        'map_lat': map_lat,
        'map_lng': map_lng,
        'map_is_approximate': map_is_approximate,
        'public_map_url': f"https://www.google.com/maps/search/?api=1&query={map_lat},{map_lng}",
        'is_favorite': (
            ListingFavorite.objects.filter(user=request.user, listing=listing).exists()
            if request.user.is_authenticated else False
        ),
        'is_in_comparison': listing.id in request.session.get('comparison_listing_ids', []),
    })


@login_required
@require_POST
def favorite_toggle_view(request, listing_id):
    listing = get_object_or_404(Listing.objects.filter(PUBLIC_LISTING_FILTER), id=listing_id)
    favorite, created = ListingFavorite.objects.get_or_create(
        user=request.user,
        listing=listing,
    )
    if not created:
        favorite.delete()
        messages.info(request, _("Listing removed from favourites."))
    else:
        MarketplaceAnalyticsEvent.objects.create(
            event_type=MarketplaceAnalyticsEvent.EventType.FAVORITE,
            listing=listing,
            user=request.user,
            ip_hash=_analytics_ip_hash(request),
            path=request.get_full_path(),
        )
        messages.success(request, _("Listing added to favourites."))
    fallback = reverse('catalog:listing_detail', kwargs={'slug': listing.slug})
    return redirect(safe_internal_redirect(request, fallback))


@login_required
def favorites_view(request):
    favorites = ListingFavorite.objects.filter(user=request.user).select_related(
        'listing', 'listing__category', 'listing__subcategory', 'listing__location'
    ).prefetch_related('listing__images')
    return render(request, 'public/favorites.html', {
        'favorites': favorites,
    })


@login_required
@require_POST
def saved_search_create_view(request):
    name = request.POST.get('name', '').strip()
    if not name:
        messages.error(request, _("Give this saved search a name."))
        return redirect(safe_internal_redirect(request, reverse('catalog:search')))

    filters = {
        key: value
        for key, value in request.POST.items()
        if key not in ('name', 'csrfmiddlewaretoken') and value
    }
    SavedSearch.objects.create(
        user=request.user,
        name=name[:120],
        filters=filters,
    )
    messages.success(request, _("Search saved. You can manage its alerts from My Saved Searches."))
    return redirect(safe_internal_redirect(request, reverse('catalog:search')))


@login_required
def saved_searches_view(request):
    searches = SavedSearch.objects.filter(user=request.user)
    if request.method == 'POST':
        search_id = request.POST.get('search_id')
        saved_search = get_object_or_404(searches, id=search_id)
        action = request.POST.get('action')
        if action == 'toggle':
            saved_search.is_active = not saved_search.is_active
            saved_search.save(update_fields=['is_active', 'updated_at'])
        elif action == 'delete':
            saved_search.delete()
            messages.info(request, _("Saved search deleted."))
            return redirect('catalog:saved_searches')
        elif action == 'run':
            query = saved_search.filters
            return redirect(f"{reverse('catalog:search')}?{urlencode(query)}")
    return render(request, 'public/saved_searches.html', {'saved_searches': searches})


@require_POST
def comparison_toggle_view(request, listing_id):
    listing = get_object_or_404(Listing.objects.filter(PUBLIC_LISTING_FILTER), id=listing_id)
    ids = list(request.session.get('comparison_listing_ids', []))
    if listing.id in ids:
        ids.remove(listing.id)
        messages.info(request, _("Listing removed from comparison."))
    else:
        if len(ids) >= 4:
            messages.warning(request, _("You can compare up to 4 listings at a time."))
            return redirect(safe_internal_redirect(request, reverse('catalog:comparison')))
        ids.append(listing.id)
        MarketplaceAnalyticsEvent.objects.create(
            event_type=MarketplaceAnalyticsEvent.EventType.COMPARISON,
            listing=listing,
            user=request.user if request.user.is_authenticated else None,
            ip_hash=_analytics_ip_hash(request),
            path=request.get_full_path(),
        )
        messages.success(request, _("Listing added to comparison."))
    request.session['comparison_listing_ids'] = ids
    request.session.modified = True
    return redirect(safe_internal_redirect(request, reverse('catalog:comparison')))


def comparison_view(request):
    ids = request.session.get('comparison_listing_ids', [])
    listings = list(
        Listing.objects.filter(id__in=ids).filter(PUBLIC_LISTING_FILTER)
        .select_related('category', 'subcategory', 'location', 'coordinator')
        .prefetch_related('images')
    )
    listings.sort(key=lambda listing: ids.index(listing.id))
    return render(request, 'public/comparison.html', {'comparison_listings': listings})


def sitemap_xml_view(request):
    listings = Listing.objects.filter(PUBLIC_LISTING_FILTER).select_related(
        'category', 'subcategory'
    ).order_by('-updated_at')
    urls = [
        (request.build_absolute_uri(reverse('catalog:home')), timezone.now()),
        (request.build_absolute_uri(reverse('catalog:search')), timezone.now()),
    ]
    urls.extend([
        (
            request.build_absolute_uri(
                reverse('catalog:listing_detail', kwargs={'slug': listing.slug})
            ),
            listing.updated_at,
        )
        for listing in listings
    ])
    url_entries = ''.join(
        '<url><loc>{loc}</loc><lastmod>{lastmod}</lastmod><changefreq>weekly</changefreq></url>'.format(
            loc=str(loc).replace('&', '&amp;'),
            lastmod=lastmod.strftime('%Y-%m-%d'),
        )
        for loc, lastmod in urls
    )
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + url_entries + '</urlset>'
    return HttpResponse(xml, content_type='application/xml')


def robots_txt_view(request):
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin/\n"
        "Disallow: /accounts/\n"
        "Disallow: /dashboard/\n"
        f"Sitemap: {request.build_absolute_uri(reverse('catalog:sitemap'))}\n"
    )
    return HttpResponse(content, content_type='text/plain')


def manifest_view(request):
    content = (
        '{'
        '"name":"Imovexa Marketplace",'
        '"short_name":"Imovexa",'
        '"description":"Find properties and vehicles across Cameroon.",'
        '"start_url":"/","scope":"/","display":"standalone",'
        '"background_color":"#f8fafc","theme_color":"#1e3a8a",'
        '"icons":[{"src":"/static/img/imovexa-icon.svg","sizes":"any","type":"image/svg+xml","purpose":"any maskable"}]'
        '}'
    )
    return HttpResponse(content, content_type='application/manifest+json')


def pwa_icon_view(request):
    try:
        icon_path = settings.BASE_DIR / 'static' / 'img' / 'imovexa-icon.svg'
        content = icon_path.read_text(encoding='utf-8')
    except OSError:
        content = '<svg xmlns="http://www.w3.org/2000/svg"></svg>'
    return HttpResponse(content, content_type='image/svg+xml')


def service_worker_view(request):
    try:
        worker_path = settings.BASE_DIR / 'static' / 'service-worker.js'
        content = worker_path.read_text(encoding='utf-8')
    except OSError:
        content = "self.addEventListener('fetch', function () {});"
    return HttpResponse(content, content_type='application/javascript')
