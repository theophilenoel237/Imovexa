import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from .storage import ProtectedDocumentStorage


CATEGORY_TRANSLATIONS = {
    'Residential Properties': 'Biens Résidentiels',
    'Land & Plots': 'Terrains & Parcelles',
    'Vehicles': 'Véhicules & Voitures',
    'Commercial Properties': 'Locaux Commerciaux',
    'Commercial Property': 'Bien Commercial',
    'Other': 'Autre',
}

SUBCATEGORY_TRANSLATIONS = {
    'House': 'Maison',
    'Apartment': 'Appartement',
    'Studio': 'Studio',
    'Room': 'Chambre',
    'Villa': 'Villa',
    'Residential Plot': 'Parcelle Résidentielle',
    'Commercial Land': 'Terrain Commercial',
    'Agricultural Land': 'Terrain Agricole',
    'Car / Sedan': 'Voiture / Berline',
    'SUV / 4x4': 'SUV / 4x4',
    'Van / Minibus': 'Van / Minibus',
    'Motorcycle': 'Moto',
    'Shop / Boutique': 'Boutique / Magasin',
    'Office Space': 'Espace de Bureaux',
    'Warehouse': 'Entrepôt',
}


class Category(models.Model):
    """
    Main category for marketplace items (e.g., Residential Properties, Land, Vehicles, Commercial).
    Managed by the HOD.
    """
    class CategoryType(models.TextChoices):
        PROPERTY = 'PROPERTY', _('Residential Property')
        LAND = 'LAND', _('Land & Plots')
        VEHICLE = 'VEHICLE', _('Vehicles')
        COMMERCIAL = 'COMMERCIAL', _('Commercial Property')
        OTHER = 'OTHER', _('Other')

    name = models.CharField(max_length=100, unique=True)
    name_fr = models.CharField(max_length=100, blank=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    category_type = models.CharField(
        max_length=20,
        choices=CategoryType.choices,
        default=CategoryType.PROPERTY
    )
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=50, default='bi-tags', help_text='Bootstrap Icon name (e.g., bi-house, bi-car-front, bi-geo-alt)')
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'
        ordering = ['sort_order', 'name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if not self.name_fr:
            self.name_fr = CATEGORY_TRANSLATIONS.get(self.name, self.name)
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        from django.utils import translation
        lang = translation.get_language() or 'en'
        if lang.startswith('fr'):
            return self.name_fr or CATEGORY_TRANSLATIONS.get(self.name, self.name)
        return self.name

    def __str__(self):
        return self.display_name


class SubCategory(models.Model):
    """
    Subcategory linked to a main category (e.g. House, Apartment, Studio, Room, Car, SUV, Van).
    """
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='subcategories')
    name = models.CharField(max_length=100)
    name_fr = models.CharField(max_length=100, blank=True)
    slug = models.SlugField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Subcategory'
        verbose_name_plural = 'Subcategories'
        ordering = ['sort_order', 'name']
        unique_together = ('category', 'name')

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        if not self.name_fr:
            self.name_fr = SUBCATEGORY_TRANSLATIONS.get(self.name, self.name)
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        from django.utils import translation
        lang = translation.get_language() or 'en'
        if lang.startswith('fr'):
            return self.name_fr or SUBCATEGORY_TRANSLATIONS.get(self.name, self.name)
        return self.name

    def __str__(self):
        return f"{self.category.display_name} > {self.display_name}"


class Location(models.Model):
    """
    Geographical location information for properties and vehicles.
    Supports specific neighborhood searches (e.g. Chirak), landmarks, and map coordinates.
    """
    country = models.CharField(max_length=100, default='Cameroon')
    region_or_state = models.CharField('Region / State', max_length=100, default='Littoral')
    city = models.CharField('City / Town', max_length=100, default='Douala', db_index=True)
    quarter_or_neighborhood = models.CharField(
        'Quarter / Neighborhood',
        max_length=120,
        db_index=True,
        help_text='Specific neighborhood name (e.g., Chirak, Bonapriso, Akwa, Bastos)'
    )
    nearby_landmark = models.CharField(
        'Nearby Landmark / Directions',
        max_length=200,
        blank=True,
        help_text='Nearby reference point (e.g., Near Total Station, opposite St. Paul School)'
    )
    street_address = models.CharField('Street Address', max_length=255, blank=True)
    latitude = models.DecimalField('Latitude', max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField('Longitude', max_digits=9, decimal_places=6, null=True, blank=True)
    is_exact_address_hidden = models.BooleanField(
        'Hide exact street address on public listing',
        default=False,
        help_text='For privacy/security, display only the quarter and landmark until visit confirmation'
    )

    class Meta:
        verbose_name = 'Location'
        verbose_name_plural = 'Locations'

    def clean(self):
        super().clean()
        errors = {}
        if (self.latitude is None) != (self.longitude is None):
            errors['latitude'] = _('Enter both latitude and longitude, or leave both blank.')
            errors['longitude'] = _('Enter both latitude and longitude, or leave both blank.')
        if self.latitude is not None and not -90 <= self.latitude <= 90:
            errors['latitude'] = _('Latitude must be between -90 and 90 degrees.')
        if self.longitude is not None and not -180 <= self.longitude <= 180:
            errors['longitude'] = _('Longitude must be between -180 and 180 degrees.')
        if errors:
            raise ValidationError(errors)

    def clean_fields(self, exclude=None):
        for field_name in ('latitude', 'longitude'):
            value = getattr(self, field_name)
            if isinstance(value, float):
                setattr(self, field_name, Decimal(str(value)))
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.quarter_or_neighborhood}, {self.city} ({self.country})"

    @property
    def display_location(self):
        parts = [self.quarter_or_neighborhood, self.city]
        if self.nearby_landmark:
            parts.append(f"({self.nearby_landmark})")
        return ", ".join(parts)

    @property
    def google_maps_url(self):
        if self.latitude and self.longitude:
            return f"https://www.google.com/maps/search/?api=1&query={self.latitude},{self.longitude}"
        query = f"{self.quarter_or_neighborhood}, {self.city}, {self.country}"
        return f"https://www.google.com/maps/search/?api=1&query={query.replace(' ', '+')}"


class Listing(models.Model):
    """
    Master listing model for properties and vehicles.
    Enforces coordinator ownership, HOD moderation, and dynamic attribute storage.
    """

    class TransactionType(models.TextChoices):
        RENT = 'RENT', _('For Rent')
        SALE = 'SALE', _('For Sale')
        LEASE = 'LEASE', _('For Lease')

    class PricePeriod(models.TextChoices):
        MONTHLY = 'MONTHLY', _('Per Month')
        DAILY = 'DAILY', _('Per Day')
        YEARLY = 'YEARLY', _('Per Year')
        ONE_TIME = 'TOTAL', _('Total Purchase Price')

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', _('Draft')
        AVAILABLE = 'AVAILABLE', _('Available')
        RESERVED = 'RESERVED', _('Reserved')
        RENTED = 'RENTED', _('Rented')
        SOLD = 'SOLD', _('Sold')
        UNAVAILABLE = 'UNAVAILABLE', _('Unavailable')
        ARCHIVED = 'ARCHIVED', _('Archived')

    class SaleReviewStatus(models.TextChoices):
        NOT_REQUIRED = 'NOT_REQUIRED', _('Not Required')
        PENDING = 'PENDING', _('Pending Administrator Review')
        APPROVED = 'APPROVED', _('Approved')
        REJECTED = 'REJECTED', _('Changes Required')

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = 'UNVERIFIED', _('Not Verified')
        PENDING = 'PENDING', _('Verification Pending')
        VERIFIED = 'VERIFIED', _('Verified')
        REJECTED = 'REJECTED', _('Verification Rejected')

    # Identification & Ownership
    reference_code = models.CharField(
        max_length=30,
        unique=True,
        db_index=True,
        help_text='Unique identifier e.g. IMX-2026-0012'
    )
    coordinator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='listings',
        verbose_name='Listing Coordinator'
    )

    # Core Details
    title = models.CharField(max_length=255)
    title_fr = models.CharField('French Title', max_length=255, blank=True)
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    description = models.TextField('Full Description')
    description_fr = models.TextField('French Full Description', blank=True)
    
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='listings')
    subcategory = models.ForeignKey(SubCategory, on_delete=models.PROTECT, related_name='listings')
    location = models.OneToOneField(Location, on_delete=models.CASCADE, related_name='listing')

    # Commercial Terms
    listing_type = models.CharField(
        'Transaction Type',
        max_length=10,
        choices=TransactionType.choices,
        default=TransactionType.RENT
    )
    price = models.DecimalField('Price', max_digits=12, decimal_places=0)
    currency = models.CharField('Currency', max_length=10, default='FCFA')
    price_period = models.CharField(
        'Price Period',
        max_length=10,
        choices=PricePeriod.choices,
        default=PricePeriod.MONTHLY
    )
    is_price_negotiable = models.BooleanField('Price is Negotiable', default=True)

    # Lifecycle Status
    status = models.CharField(
        'Listing Status',
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True
    )
    status_changed_at = models.DateTimeField(default=timezone.now)
    sale_review_status = models.CharField(
        max_length=16,
        choices=SaleReviewStatus.choices,
        default=SaleReviewStatus.NOT_REQUIRED,
        db_index=True,
    )
    verification_status = models.CharField(
        max_length=16,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
        db_index=True,
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_listings',
    )
    availability_confirmed_at = models.DateTimeField(null=True, blank=True)
    availability_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='availability_confirmed_listings',
    )

    # Transparent rental cost breakdown
    rental_deposit = models.DecimalField(
        'Security / Advance Deposit', max_digits=12, decimal_places=0,
        null=True, blank=True,
    )
    rental_agency_fee = models.DecimalField(
        'Agency Fee', max_digits=12, decimal_places=0,
        null=True, blank=True,
    )
    rental_service_charge = models.DecimalField(
        'Monthly Service Charge', max_digits=12, decimal_places=0,
        null=True, blank=True,
    )
    rental_utility_charge = models.DecimalField(
        'Estimated Monthly Utilities', max_digits=12, decimal_places=0,
        null=True, blank=True,
    )

    # ==========================================
    # Residential & Commercial Property Specs
    # ==========================================
    bedrooms = models.PositiveSmallIntegerField('Bedrooms (Chambres)', null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField('Bathrooms (Douches)', null=True, blank=True)
    living_rooms = models.PositiveSmallIntegerField('Living Rooms (Salons)', null=True, blank=True)
    kitchen_type = models.CharField('Kitchen Facilities', max_length=100, blank=True)
    surface_area_sqm = models.DecimalField('Surface Area (m²)', max_digits=8, decimal_places=2, null=True, blank=True)
    has_water_borehole = models.BooleanField('Water Borehole / Forage d\'eau', default=False)
    has_electricity_meter = models.BooleanField('Dedicated Electricity Meter', default=False)
    has_parking = models.BooleanField('Parking / Garage Space', default=False)
    is_furnished = models.BooleanField('Furnished (Meublé)', default=False)

    # ==========================================
    # Vehicle Specifics
    # ==========================================
    class Transmission(models.TextChoices):
        AUTOMATIC = 'AUTO', _('Automatic')
        MANUAL = 'MANUAL', _('Manual')

    class FuelType(models.TextChoices):
        PETROL = 'PETROL', _('Petrol / Essence')
        DIESEL = 'DIESEL', _('Diesel / Gasoil')
        HYBRID = 'HYBRID', _('Hybrid')
        ELECTRIC = 'ELECTRIC', _('Electric')

    vehicle_make = models.CharField('Make (Brand)', max_length=80, blank=True)
    vehicle_model = models.CharField('Model', max_length=80, blank=True)
    vehicle_year = models.PositiveSmallIntegerField('Year of Manufacture', null=True, blank=True)
    mileage_km = models.PositiveIntegerField('Mileage (km)', null=True, blank=True)
    transmission = models.CharField(
        'Transmission',
        max_length=10,
        choices=Transmission.choices,
        blank=True
    )
    fuel_type = models.CharField(
        'Fuel Type',
        max_length=15,
        choices=FuelType.choices,
        blank=True
    )
    vehicle_color = models.CharField('Color', max_length=50, blank=True)

    # ==========================================
    # Land Specifics
    # ==========================================
    land_size_sqm = models.DecimalField('Land Area (m²)', max_digits=10, decimal_places=2, null=True, blank=True)
    has_land_title = models.BooleanField('Land Title (Titre Foncier)', default=False)
    zoning_type = models.CharField('Zoning / Usage', max_length=100, blank=True, help_text='Residential, Agricultural, Industrial, etc.')

    # Metadata & Tracking
    views_count = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField('Featured Listing', default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Listing'
        verbose_name_plural = 'Listings'
        ordering = ['-created_at']

    def clean(self):
        super().clean()
        errors = {}
        if self.category_id and self.subcategory_id:
            subcategory_category_id = (
                SubCategory.objects.filter(pk=self.subcategory_id)
                .values_list('category_id', flat=True)
                .first()
            )
            if subcategory_category_id != self.category_id:
                errors['subcategory'] = _('Choose a subcategory belonging to the selected category.')
        if self.price is not None and self.price <= 0:
            errors['price'] = _('Price must be greater than zero.')
        if self.surface_area_sqm is not None and self.surface_area_sqm <= 0:
            errors['surface_area_sqm'] = _('Surface area must be greater than zero.')
        if self.land_size_sqm is not None and self.land_size_sqm <= 0:
            errors['land_size_sqm'] = _('Land area must be greater than zero.')
        if self.vehicle_year is not None and not 1886 <= self.vehicle_year <= timezone.localdate().year + 1:
            errors['vehicle_year'] = _('Enter a valid vehicle year.')
        for field_name in (
            'rental_deposit',
            'rental_agency_fee',
            'rental_service_charge',
            'rental_utility_charge',
        ):
            amount = getattr(self, field_name)
            if amount is not None and amount < 0:
                errors[field_name] = _('The cost must be zero or greater.')
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self._state.adding:
            if (
                self.listing_type == self.TransactionType.SALE
                and self.sale_review_status == self.SaleReviewStatus.NOT_REQUIRED
            ):
                self.sale_review_status = self.SaleReviewStatus.PENDING
        elif self.listing_type != self.TransactionType.SALE:
            self.sale_review_status = self.SaleReviewStatus.NOT_REQUIRED

        if not self.reference_code:
            prefix = 'IMX'
            if self.category.category_type == Category.CategoryType.VEHICLE:
                prefix = 'IMX-CAR'
            elif self.category.category_type == Category.CategoryType.LAND:
                prefix = 'IMX-LND'
            else:
                prefix = 'IMX-PRP'
            random_part = uuid.uuid4().hex[:6].upper()
            self.reference_code = f"{prefix}-{random_part}"

        if not self.slug:
            base_slug = slugify(self.title)
            if not base_slug:
                base_slug = self.reference_code.lower()
            self.slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"

        if self.status == self.Status.AVAILABLE and not self.published_at:
            self.published_at = timezone.now()

        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.reference_code}] {self.display_title} - {self.get_status_display()}"

    @property
    def display_title(self):
        from django.utils import translation
        lang = translation.get_language() or 'en'
        if lang.startswith('fr') and self.title_fr:
            return self.title_fr
        return self.title

    @property
    def display_description(self):
        from django.utils import translation
        lang = translation.get_language() or 'en'
        if lang.startswith('fr') and self.description_fr:
            return self.description_fr
        return self.description

    @property
    def is_publicly_visible(self):
        """Only AVAILABLE (or RESERVED with notice) are visible to the public."""
        return self.status in [self.Status.AVAILABLE, self.Status.RESERVED]

    @property
    def primary_image(self):
        img = self.images.filter(is_primary=True).first()
        if not img:
            img = self.images.first()
        return img

    @property
    def formatted_price(self):
        # Format integer price with commas/spaces
        formatted = f"{int(self.price):,}".replace(',', ' ')
        if self.listing_type == self.TransactionType.RENT:
            return f"{formatted} {self.currency} / {self.get_price_period_display()}"
        return f"{formatted} {self.currency}"

    @property
    def is_vehicle(self):
        return self.category.category_type == Category.CategoryType.VEHICLE

    @property
    def is_land(self):
        return self.category.category_type == Category.CategoryType.LAND

    @property
    def is_property(self):
        return self.category.category_type in [Category.CategoryType.PROPERTY, Category.CategoryType.COMMERCIAL]

    @property
    def rental_initial_cost(self):
        if self.listing_type != self.TransactionType.RENT:
            return None
        return sum(
            (amount for amount in (
                self.price,
                self.rental_deposit,
                self.rental_agency_fee,
            ) if amount is not None),
            start=0,
        )

    @property
    def rental_estimated_monthly_cost(self):
        if self.listing_type != self.TransactionType.RENT:
            return None
        return sum(
            (amount for amount in (
                self.price,
                self.rental_service_charge,
                self.rental_utility_charge,
            ) if amount is not None),
            start=0,
        )


class ListingImage(models.Model):
    """Multiple images for a single listing."""
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='listings/%Y/%m/')
    caption = models.CharField(max_length=150, blank=True)
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Listing Image'
        verbose_name_plural = 'Listing Images'
        ordering = ['sort_order', 'id']

    def __str__(self):
        return f"Image for {self.listing.reference_code}"


class ListingDocument(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='documents')
    file = models.FileField(storage=ProtectedDocumentStorage(), upload_to='listing_documents/')
    title = models.CharField(max_length=150)
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['uploaded_at']

    def __str__(self):
        return f"{self.title} ({self.listing.reference_code})"


class ListingFavorite(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='favorite_listings',
    )
    listing = models.ForeignKey(
        Listing,
        on_delete=models.CASCADE,
        related_name='favorited_by',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ('user', 'listing')
        ordering = ['-created_at']


class SavedSearch(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_searches',
    )
    name = models.CharField(max_length=120)
    filters = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)
    last_alert_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']


class MarketplaceAnalyticsEvent(models.Model):
    class EventType(models.TextChoices):
        LISTING_VIEW = 'LISTING_VIEW', _('Listing View')
        SEARCH = 'SEARCH', _('Search')
        FAVORITE = 'FAVORITE', _('Favorite')
        COMPARISON = 'COMPARISON', _('Comparison')

    event_type = models.CharField(max_length=20, choices=EventType.choices)
    listing = models.ForeignKey(
        Listing,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='analytics_events',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='marketplace_analytics_events',
    )
    ip_hash = models.CharField(max_length=64, blank=True)
    path = models.CharField(max_length=500, blank=True)
    metadata = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
