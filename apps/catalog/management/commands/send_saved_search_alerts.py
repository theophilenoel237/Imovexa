import logging
import math

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Listing, SavedSearch
from apps.catalog.search import BILINGUAL_KEYWORD_MAP
from apps.core.notifications import deliver_notification_email


logger = logging.getLogger(__name__)

TEXT_FILTERS = {
    'q',
    'location',
    'city',
    'category',
    'subcategory',
    'type',
    'furnished',
    'parking',
    'make',
    'model',
    'transmission',
    'fuel_type',
    'vehicle_color',
    'verified',
    'lat',
    'lng',
    'radius',
}
FLOAT_FILTERS = {'min_price', 'max_price', 'surface_min', 'lat', 'lng', 'radius'}
INTEGER_FILTERS = {
    'bedrooms',
    'bathrooms',
    'year_min',
    'year_max',
    'mileage_max',
}


def _normalize_filters(filters, saved_search):
    if not isinstance(filters, dict):
        logger.warning(
            'Skipping saved search %s: filters must be a JSON object.',
            saved_search.pk,
        )
        return None

    normalized = {}
    for key, value in filters.items():
        if key not in TEXT_FILTERS | FLOAT_FILTERS | INTEGER_FILTERS:
            continue
        if value is None or value == '':
            normalized[key] = ''
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            logger.warning(
                'Skipping saved search %s: invalid value for filter %s.',
                saved_search.pk,
                key,
            )
            return None

        if key in FLOAT_FILTERS:
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = math.nan
            if not math.isfinite(number):
                logger.warning(
                    'Skipping saved search %s: invalid value for filter %s.',
                    saved_search.pk,
                    key,
                )
                return None
            normalized[key] = str(number)
        elif key in INTEGER_FILTERS:
            if not isinstance(value, (str, int)) or isinstance(value, bool):
                logger.warning(
                    'Skipping saved search %s: invalid value for filter %s.',
                    saved_search.pk,
                    key,
                )
                return None
            try:
                number = int(value)
            except (TypeError, ValueError):
                logger.warning(
                    'Skipping saved search %s: invalid value for filter %s.',
                    saved_search.pk,
                    key,
                )
                return None
            normalized[key] = str(number)
        else:
            if not isinstance(value, str):
                logger.warning(
                    'Skipping saved search %s: invalid value for filter %s.',
                    saved_search.pk,
                    key,
                )
                return None
            normalized[key] = value.strip()

    for key, choices in (
        ('type', {choice for choice, _ in Listing.TransactionType.choices}),
        ('transmission', {choice for choice, _ in Listing.Transmission.choices}),
        ('fuel_type', {choice for choice, _ in Listing.FuelType.choices}),
        ('furnished', {'0', '1'}),
        ('parking', {'0', '1'}),
        ('verified', {'0', '1'}),
    ):
        value = normalized.get(key, '')
        if value and value not in choices:
            logger.warning(
                'Skipping saved search %s: unsupported value for filter %s.',
                saved_search.pk,
                key,
            )
            return None

    for key in ('min_price', 'max_price'):
        if normalized.get(key) and float(normalized[key]) < 0:
            logger.warning(
                'Skipping saved search %s: negative value for filter %s.',
                saved_search.pk,
                key,
            )
            return None

    if normalized.get('min_price') and normalized.get('max_price'):
        if float(normalized['min_price']) > float(normalized['max_price']):
            normalized['_empty_price_range'] = '1'

    has_latitude = bool(normalized.get('lat'))
    has_longitude = bool(normalized.get('lng'))
    if has_latitude != has_longitude:
        logger.warning(
            'Skipping saved search %s: latitude and longitude must be provided together.',
            saved_search.pk,
        )
        return None
    if has_latitude:
        latitude = float(normalized['lat'])
        longitude = float(normalized['lng'])
        radius = float(normalized.get('radius') or '25')
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180 and radius > 0):
            logger.warning(
                'Skipping saved search %s: invalid coordinate or radius filter.',
                saved_search.pk,
            )
            return None

    return normalized


def _apply_search_filters(listings, filters):
    if filters.get('_empty_price_range'):
        return listings.none()

    if filters.get('q'):
        value = filters['q']
        query_filter = (
            Q(title__icontains=value)
            | Q(title_fr__icontains=value)
            | Q(description__icontains=value)
            | Q(description_fr__icontains=value)
            | Q(reference_code__icontains=value)
            | Q(category__name__icontains=value)
            | Q(category__name_fr__icontains=value)
            | Q(subcategory__name__icontains=value)
            | Q(subcategory__name_fr__icontains=value)
            | Q(vehicle_make__icontains=value)
            | Q(vehicle_model__icontains=value)
            | Q(location__quarter_or_neighborhood__icontains=value)
            | Q(location__nearby_landmark__icontains=value)
            | Q(location__city__icontains=value)
        )
        for word in value.lower().split():
            if word in ('vente', 'vendre', 'sale'):
                query_filter |= Q(listing_type=Listing.TransactionType.SALE)
            elif word in ('location', 'louer', 'rent'):
                query_filter |= Q(listing_type=Listing.TransactionType.RENT)

            for synonym in BILINGUAL_KEYWORD_MAP.get(word, []):
                if synonym in ('sale', 'for sale'):
                    query_filter |= Q(listing_type=Listing.TransactionType.SALE)
                elif synonym in ('rent', 'for rent'):
                    query_filter |= Q(listing_type=Listing.TransactionType.RENT)
                query_filter |= (
                    Q(title__icontains=synonym)
                    | Q(title_fr__icontains=synonym)
                    | Q(description__icontains=synonym)
                    | Q(description_fr__icontains=synonym)
                    | Q(category__name__icontains=synonym)
                    | Q(category__name_fr__icontains=synonym)
                    | Q(subcategory__name__icontains=synonym)
                    | Q(subcategory__name_fr__icontains=synonym)
                )
        listings = listings.filter(query_filter)

    if filters.get('location'):
        value = filters['location']
        listings = listings.filter(
            Q(location__quarter_or_neighborhood__icontains=value)
            | Q(location__nearby_landmark__icontains=value)
            | Q(location__city__icontains=value)
        )
    if filters.get('city'):
        listings = listings.filter(location__city__iexact=filters['city'])
    if filters.get('category'):
        listings = listings.filter(category__slug=filters['category'])
    if filters.get('subcategory'):
        listings = listings.filter(subcategory__slug=filters['subcategory'])
    if filters.get('type'):
        listings = listings.filter(listing_type=filters['type'])

    if filters.get('min_price'):
        listings = listings.filter(price__gte=float(filters['min_price']))
    if filters.get('max_price'):
        listings = listings.filter(price__lte=float(filters['max_price']))
    if filters.get('bedrooms'):
        listings = listings.filter(bedrooms__gte=int(filters['bedrooms']))
    if filters.get('bathrooms'):
        listings = listings.filter(bathrooms__gte=int(filters['bathrooms']))
    if filters.get('furnished') == '1':
        listings = listings.filter(is_furnished=True)
    if filters.get('parking') == '1':
        listings = listings.filter(has_parking=True)
    if filters.get('surface_min'):
        listings = listings.filter(
            surface_area_sqm__gte=float(filters['surface_min'])
        )

    if filters.get('make'):
        listings = listings.filter(vehicle_make__icontains=filters['make'])
    if filters.get('model'):
        listings = listings.filter(vehicle_model__icontains=filters['model'])
    if filters.get('year_min'):
        listings = listings.filter(vehicle_year__gte=int(filters['year_min']))
    if filters.get('year_max'):
        listings = listings.filter(vehicle_year__lte=int(filters['year_max']))
    if filters.get('mileage_max'):
        listings = listings.filter(mileage_km__lte=int(filters['mileage_max']))
    if filters.get('transmission'):
        listings = listings.filter(transmission=filters['transmission'])
    if filters.get('fuel_type'):
        listings = listings.filter(fuel_type=filters['fuel_type'])
    if filters.get('vehicle_color'):
        listings = listings.filter(
            vehicle_color__icontains=filters['vehicle_color']
        )
    if filters.get('verified') == '1':
        listings = listings.filter(
            verification_status=Listing.VerificationStatus.VERIFIED
        )

    if filters.get('lat') and filters.get('lng'):
        origin_lat = float(filters['lat'])
        origin_lng = float(filters['lng'])
        radius_km = float(filters.get('radius') or '25')
        lat_delta = radius_km / 111.0
        lng_delta = radius_km / (
            111.320 * max(math.cos(math.radians(origin_lat)), 0.01)
        )
        candidates = listings.filter(
            location__latitude__isnull=False,
            location__longitude__isnull=False,
            location__latitude__gte=origin_lat - lat_delta,
            location__latitude__lte=origin_lat + lat_delta,
            location__longitude__gte=origin_lng - lng_delta,
            location__longitude__lte=origin_lng + lng_delta,
        ).select_related('location').distinct()

        nearby = []
        origin_lat_rad = math.radians(origin_lat)
        origin_lng_rad = math.radians(origin_lng)
        for listing in candidates:
            listing_lat = math.radians(float(listing.location.latitude))
            listing_lng = math.radians(float(listing.location.longitude))
            dlat = listing_lat - origin_lat_rad
            dlng = listing_lng - origin_lng_rad
            value = (
                math.sin(dlat / 2) ** 2
                + math.cos(origin_lat_rad)
                * math.cos(listing_lat)
                * math.sin(dlng / 2) ** 2
            )
            distance = 6371.0 * 2 * math.asin(math.sqrt(value))
            if distance <= radius_km:
                nearby.append((distance, listing))
        nearby.sort(key=lambda item: item[0])
        return [listing for _, listing in nearby]

    return listings.distinct()


class Command(BaseCommand):
    help = 'Send email alerts for newly published listings matching active saved searches.'

    def handle(self, *args, **options):
        public_filter = (
            Q(status__in=[Listing.Status.AVAILABLE, Listing.Status.RESERVED])
            & (
                ~Q(listing_type=Listing.TransactionType.SALE)
                | Q(sale_review_status=Listing.SaleReviewStatus.APPROVED)
            )
        )
        sent = 0
        delivered_listing_ids = {}
        for saved in SavedSearch.objects.filter(is_active=True).select_related('user'):
            if not saved.user.email:
                continue

            filters = _normalize_filters(saved.filters, saved)
            if filters is None:
                continue

            since = saved.last_alert_at or saved.created_at
            listings = Listing.objects.filter(
                public_filter,
                created_at__gt=since,
            ).select_related('category', 'subcategory', 'location')
            listings = _apply_search_filters(listings, filters)
            if not listings:
                continue

            already_delivered = delivered_listing_ids.setdefault(saved.user_id, set())
            if not isinstance(listings, list):
                listings = listings.exclude(
                    pk__in=already_delivered,
                ).order_by('-created_at')[:20]
            else:
                listings = sorted(
                    (
                        listing for listing in listings
                        if listing.pk not in already_delivered
                    ),
                    key=lambda listing: listing.created_at,
                    reverse=True,
                )[:20]
            if not listings:
                saved.last_alert_at = timezone.now()
                saved.save(update_fields=['last_alert_at', 'updated_at'])
                continue

            body_lines = [
                f"New listings matched your saved search '{saved.name}'.",
                '',
            ]
            for listing in listings:
                body_lines.append(
                    f"- {listing.display_title}: {listing.formatted_price}"
                )
                body_lines.append(f"  {listing.location.display_location}")

            delivered = deliver_notification_email(
                subject=f"Imovexa alert: {saved.name}",
                body='\n'.join(body_lines),
                recipients=[saved.user.email],
            )
            if delivered:
                already_delivered.update(listing.pk for listing in listings)
                saved.last_alert_at = timezone.now()
                saved.save(update_fields=['last_alert_at', 'updated_at'])
                sent += 1

        self.stdout.write(self.style.SUCCESS(f'Sent {sent} saved-search alert(s).'))
