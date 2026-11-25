from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Q, F
from django.core.paginator import Paginator
from django.contrib import messages
from django.utils import timezone

from .models import Listing, Category, SubCategory, Location
from apps.inquiries.forms import PublicInquiryForm
from apps.inquiries.models import Inquiry, Appointment
from apps.core.models import ActivityLog


PUBLIC_LISTING_FILTER = (
    Q(status__in=[Listing.Status.AVAILABLE, Listing.Status.RESERVED]) &
    (~Q(listing_type=Listing.TransactionType.SALE) |
     Q(sale_review_status=Listing.SaleReviewStatus.APPROVED))
)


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
            queryset = queryset.filter(price__gte=float(min_price))
        except ValueError:
            pass

    if max_price:
        try:
            queryset = queryset.filter(price__lte=float(max_price))
        except ValueError:
            pass

    if bedrooms:
        try:
            queryset = queryset.filter(bedrooms__gte=int(bedrooms))
        except ValueError:
            pass

    # Sorting
    if sort_by == 'price_low':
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
    available_cities = Location.objects.values_list('city', flat=True).distinct().order_by('city')

    return render(request, 'public/search.html', {
        'page_obj': page_obj,
        'total_results': paginator.count,
        'categories': categories,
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
        'selected_sort': sort_by,
    })


def listing_detail_view(request, slug):
    """
    Public listing detail view:
    - Displays specifications, image gallery, location details, interactive map.
    - Handles direct customer inquiry and visit appointment request.
    """
    # Allow coordinators to preview their own drafts or allow public to view available/reserved
    if request.user.is_authenticated and request.user.is_hod:
        listing = get_object_or_404(
            Listing.objects.select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )
    elif request.user.is_authenticated and request.user.is_coordinator:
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

    # Similar listings in the same location / category
    similar_listings = Listing.objects.filter(
        PUBLIC_LISTING_FILTER,
        status=Listing.Status.AVAILABLE,
        category=listing.category
    ).exclude(id=listing.id).select_related('location')[:3]

    inquiry_form = PublicInquiryForm()

    if request.method == 'POST':
        inquiry_form = PublicInquiryForm(request.POST)
        if inquiry_form.is_valid():
            inquiry = inquiry_form.save(commit=False)
            inquiry.listing = listing
            inquiry.status = Inquiry.Status.NEW
            inquiry.save()

            # Check if visit request was submitted
            if inquiry_form.cleaned_data.get('request_visit'):
                visit_date = inquiry_form.cleaned_data.get('visit_date')
                visit_time_slot = inquiry_form.cleaned_data.get('visit_time_slot')
                Appointment.objects.create(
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

            messages.success(
                request,
                f"Thank you, {inquiry.customer_name}! Your inquiry has been registered with reference code: {inquiry.reference_number}. "
                "Our team will contact you very soon."
            )
            return redirect('catalog:listing_detail', slug=listing.slug)

    return render(request, 'public/listing_detail.html', {
        'listing': listing,
        'similar_listings': similar_listings,
        'inquiry_form': inquiry_form,
    })
