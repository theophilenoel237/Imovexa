from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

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
            if filters.get('verified') == '1':
                listings = listings.filter(
                    verification_status=Listing.VerificationStatus.VERIFIED
                )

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
