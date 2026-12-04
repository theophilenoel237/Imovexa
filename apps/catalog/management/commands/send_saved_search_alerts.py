from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone
import math

from apps.catalog.models import (
    Listing,
    SavedSearch,
)
from apps.core.notifications import deliver_notification_email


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
        for saved in SavedSearch.objects.filter(is_active=True).select_related('user'):
            if not saved.user.email:
                continue
            since = saved.last_alert_at or saved.created_at
            listings = Listing.objects.filter(public_filter).filter(created_at__gt=since)

            filters = saved.filters or {}
            if filters.get('q'):
                value = filters['q']
                listings = listings.filter(
                    Q(title__icontains=value)
                    | Q(title_fr__icontains=value)
                    | Q(vehicle_make__icontains=value)
                    | Q(vehicle_model__icontains=value)
                )
            if filters.get('location'):
                value = filters['location']
                listings = listings.filter(
                    Q(location__city__icontains=value)
                    | Q(location__quarter_or_neighborhood__icontains=value)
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
                listings = listings.filter(price__gte=filters['min_price'])
            if filters.get('max_price'):
                listings = listings.filter(price__lte=filters['max_price'])
            if filters.get('bedrooms'):
                listings = listings.filter(bedrooms__gte=filters['bedrooms'])
            if filters.get('bathrooms'):
                listings = listings.filter(bathrooms__gte=filters['bathrooms'])
            if filters.get('make'):
                listings = listings.filter(vehicle_make__icontains=filters['make'])
            if filters.get('model'):
                listings = listings.filter(vehicle_model__icontains=filters['model'])
            if filters.get('year_min'):
                listings = listings.filter(vehicle_year__gte=filters['year_min'])
            if filters.get('year_max'):
                listings = listings.filter(vehicle_year__lte=filters['year_max'])
            if filters.get('mileage_max'):
                listings = listings.filter(mileage_km__lte=filters['mileage_max'])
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
                try:
                    origin_lat = float(filters['lat'])
                    origin_lng = float(filters['lng'])
                    radius_km = float(filters.get('radius') or '25')
                    if not (-90 <= origin_lat <= 90 and -180 <= origin_lng <= 180 and radius_km > 0):
                        raise ValueError
                except (TypeError, ValueError):
                    origin_lat = origin_lng = radius_km = None

                if origin_lat is not None:
                    nearby = []
                    for listing in listings.select_related('location'):
                        if listing.location.latitude is None or listing.location.longitude is None:
                            continue
                        lat1 = math.radians(origin_lat)
                        lng1 = math.radians(origin_lng)
                        lat2 = math.radians(float(listing.location.latitude))
                        lng2 = math.radians(float(listing.location.longitude))
                        dlat = lat2 - lat1
                        dlng = lng2 - lng1
                        value = (
                            math.sin(dlat / 2) ** 2
                            + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
                        )
                        distance = 6371.0 * 2 * math.asin(math.sqrt(value))
                        if distance <= radius_km:
                            nearby.append(listing)
                    nearby.sort(key=lambda listing: listing.created_at, reverse=True)
                    listings = nearby[:20]

            if hasattr(listings, 'select_related'):
                listings = listings.select_related(
                    'category', 'subcategory', 'location'
                ).distinct().order_by('-created_at')[:20]
            if not listings:
                continue

            body_lines = [
                f"New listings matched your saved search '{saved.name}'.",
                '',
            ]
            for listing in listings:
                body_lines.append(
                    f"- {listing.display_title}: {listing.formatted_price}"
                )
                body_lines.append(
                    f"  {listing.location.display_location}"
                )

            delivered = deliver_notification_email(
                subject=f"Imovexa alert: {saved.name}",
                body='\n'.join(body_lines),
                recipients=[saved.user.email],
            )
            if delivered:
                saved.last_alert_at = timezone.now()
                saved.save(update_fields=['last_alert_at', 'updated_at'])
                sent += 1

        self.stdout.write(self.style.SUCCESS(f'Sent {sent} saved-search alert(s).'))
