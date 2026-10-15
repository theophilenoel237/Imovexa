from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Q, F
from django.core.paginator import Paginator
from django.contrib import messages
from django.utils import timezone

from .models import Listing, Category, SubCategory, Location
from apps.inquiries.forms import PublicInquiryForm
from apps.inquiries.models import Inquiry, Appointment
from apps.core.models import ActivityLog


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
        status=Listing.Status.AVAILABLE,
        is_featured=True
    ).select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images')[:6]

    recent_listings = Listing.objects.filter(
        status=Listing.Status.AVAILABLE
    ).select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images')[:9]

    categories = Category.objects.filter(is_active=True).prefetch_related('subcategories')

    # Popular quarters / neighborhoods with available listings count
    popular_quarters = [
        {'name': 'Chirak', 'city': 'Douala', 'count': Listing.objects.filter(status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Chirak').count()},
        {'name': 'Bonapriso', 'city': 'Douala', 'count': Listing.objects.filter(status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Bonapriso').count()},
        {'name': 'Akwa', 'city': 'Douala', 'count': Listing.objects.filter(status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Akwa').count()},
        {'name': 'Bastos', 'city': 'Yaoundé', 'count': Listing.objects.filter(status=Listing.Status.AVAILABLE, location__quarter_or_neighborhood__icontains='Bastos').count()},
    ]

    total_available_properties = Listing.objects.filter(status=Listing.Status.AVAILABLE).count()

    return render(request, 'public/home.html', {
        'featured_listings': featured_listings,
        'recent_listings': recent_listings,
        'categories': categories,
        'popular_quarters': popular_quarters,
        'total_available_properties': total_available_properties,
    })


def search_view(request):
    """
    Public search and filtering engine.
    Supports location-based search (Quarter like Chirak, City, Landmark),
    Category, Type (Rent/Sale), Price bounds, Bedrooms, and Ordering.
    """
    # Base queryset: only publicly visible listings (AVAILABLE or RESERVED)
    queryset = Listing.objects.filter(
        status__in=[Listing.Status.AVAILABLE, Listing.Status.RESERVED]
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

    # Apply filters
    if q:
        queryset = queryset.filter(
            Q(title__icontains=q) |
            Q(description__icontains=q) |
            Q(reference_code__icontains=q) |
            Q(vehicle_make__icontains=q) |
            Q(vehicle_model__icontains=q) |
            Q(location__quarter_or_neighborhood__icontains=q) |
            Q(location__nearby_landmark__icontains=q) |
            Q(location__city__icontains=q)
        )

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
    if request.user.is_authenticated and (request.user.is_hod or request.user.is_coordinator):
        listing = get_object_or_404(
            Listing.objects.select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )
    else:
        listing = get_object_or_404(
            Listing.objects.filter(status__in=[Listing.Status.AVAILABLE, Listing.Status.RESERVED])
            .select_related('category', 'subcategory', 'location', 'coordinator').prefetch_related('images'),
            slug=slug
        )

    # Increment view counter (avoid bot inflation if desired, basic increment)
    Listing.objects.filter(id=listing.id).update(views_count=F('views_count') + 1)
    listing.refresh_from_db(fields=['views_count'])

    # Similar listings in the same location / category
    similar_listings = Listing.objects.filter(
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
