from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.utils.translation import gettext as _
from django.db import transaction

from .models import Listing, Location, ListingImage, ListingDocument, Category, SubCategory
from .forms import ListingForm, LocationForm, ListingPhotosUploadForm, ListingDocumentsUploadForm
from apps.accounts.permissions import coordinator_plan_required
from apps.core.models import ActivityLog
from apps.core.network import safe_internal_redirect


@coordinator_plan_required
def coordinator_listings_list_view(request):
    """
    Coordinator's private dashboard view of their own listings.
    Allows filtering by status (Available, Draft, Reserved, Rented, Sold, Unavailable).
    """
    status_filter = request.GET.get('status', 'all')
    listings = Listing.objects.filter(coordinator=request.user).select_related('category', 'subcategory', 'location').prefetch_related('images')

    if status_filter != 'all':
        listings = listings.filter(status=status_filter.upper())

    # Count statistics for this coordinator only
    stats = {
        'all': Listing.objects.filter(coordinator=request.user).count(),
        'available': Listing.objects.filter(coordinator=request.user, status=Listing.Status.AVAILABLE).count(),
        'reserved': Listing.objects.filter(coordinator=request.user, status=Listing.Status.RESERVED).count(),
        'rented': Listing.objects.filter(coordinator=request.user, status=Listing.Status.RENTED).count(),
        'sold': Listing.objects.filter(coordinator=request.user, status=Listing.Status.SOLD).count(),
        'draft': Listing.objects.filter(coordinator=request.user, status=Listing.Status.DRAFT).count(),
        'unavailable': Listing.objects.filter(coordinator=request.user, status=Listing.Status.UNAVAILABLE).count(),
        'archived': Listing.objects.filter(coordinator=request.user, status=Listing.Status.ARCHIVED).count(),
    }

    return render(request, 'coordinator/listings_list.html', {
        'listings': listings,
        'status_filter': status_filter,
        'stats': stats,
    })


@coordinator_plan_required
def coordinator_listing_create_view(request):
    """
    Create a new property or vehicle listing.
    Combines listing information, location attributes, and photo uploads in a clean UI.
    """
    if not request.user.is_hod and not request.user.can_add_listing:
        messages.error(request, _("Your plan does not allow additional listings. Upgrade your subscription to continue."))
        return redirect('accounts:subscriptions')

    if request.method == 'POST':
        listing_form = ListingForm(request.POST)
        location_form = LocationForm(request.POST)
        photos_form = ListingPhotosUploadForm(request.POST, request.FILES)
        documents_form = ListingDocumentsUploadForm(request.POST, request.FILES)

        if listing_form.is_valid() and location_form.is_valid() and photos_form.is_valid() and documents_form.is_valid():
            uploaded_documents = documents_form.cleaned_data.get('documents') or []
            if (
                listing_form.cleaned_data.get('listing_type') == Listing.TransactionType.SALE
                and not uploaded_documents
            ):
                documents_form.add_error(
                    'documents',
                    _("Please attach at least one supporting ownership document for a For Sale listing."),
                )
            else:
                with transaction.atomic():
                    # Save location first
                    location = location_form.save()

                    # Save listing with coordinator ownership
                    listing = listing_form.save(commit=False)
                    listing.coordinator = request.user
                    listing.location = location
                    listing.verification_status = Listing.VerificationStatus.PENDING
                    if request.user.is_hod and listing.listing_type == Listing.TransactionType.SALE:
                        listing.sale_review_status = Listing.SaleReviewStatus.APPROVED
                    listing.save()

                    # Process uploaded images
                    files = photos_form.cleaned_data.get('photos') or []
                    for idx, file in enumerate(files):
                        ListingImage.objects.create(
                            listing=listing,
                            image=file,
                            is_primary=(idx == 0),
                            sort_order=idx
                        )
                    for file in uploaded_documents:
                        ListingDocument.objects.create(
                            listing=listing,
                            file=file,
                            title=file.name[:150],
                        )

                    ActivityLog.log(
                        actor=request.user,
                        action='LISTING_CREATED',
                        details=f"Coordinator {request.user.full_name} created listing {listing.reference_code} ({listing.title}).",
                        request=request
                    )

                    messages.success(request, f"Listing '{listing.title}' ({listing.reference_code}) created successfully!")
                    return redirect('catalog:coordinator_listings')
    else:
        listing_form = ListingForm()
        location_form = LocationForm()
        photos_form = ListingPhotosUploadForm()
        documents_form = ListingDocumentsUploadForm()

    return render(request, 'coordinator/listing_form.html', {
        'listing_form': listing_form,
        'location_form': location_form,
        'photos_form': photos_form,
        'documents_form': documents_form,
        'action_title': 'Add New Listing',
    })


@coordinator_plan_required
def coordinator_listing_edit_view(request, listing_id):
    """
    Edit an existing listing.
    STRICT OBJECT-LEVEL PERMISSION:
    Coordinator can only edit their OWN listing. HOD can edit any listing.
    """
    if request.user.is_hod:
        listing = get_object_or_404(Listing, id=listing_id)
    else:
        listing = get_object_or_404(Listing, id=listing_id)
        if listing.coordinator != request.user:
            ActivityLog.log(
                actor=request.user,
                action='UNAUTHORIZED_ACCESS_ATTEMPT',
                details=f"User {request.user.email} attempted to edit listing {listing.reference_code} owned by {listing.coordinator.email}.",
                request=request
            )
            messages.error(request, "Permission denied: You cannot edit another coordinator's listing.")
            raise PermissionDenied("You do not own this listing.")

    location = listing.location

    if request.method == 'POST':
        listing_form = ListingForm(request.POST, instance=listing)
        location_form = LocationForm(request.POST, instance=location)
        photos_form = ListingPhotosUploadForm(request.POST, request.FILES)
        documents_form = ListingDocumentsUploadForm(request.POST, request.FILES)

        if listing_form.is_valid() and location_form.is_valid() and photos_form.is_valid() and documents_form.is_valid():
            uploaded_documents = documents_form.cleaned_data.get('documents') or []
            if (
                listing_form.cleaned_data.get('listing_type') == Listing.TransactionType.SALE
                and not listing.documents.exists()
                and not uploaded_documents
            ):
                documents_form.add_error(
                    'documents',
                    _("Please attach at least one supporting ownership document for a For Sale listing."),
                )
            else:
                with transaction.atomic():
                    listing_changed = bool(listing_form.changed_data)
                    location_form.save()
                    listing = listing_form.save()
                    if listing_changed and not request.user.is_hod:
                        listing.verification_status = Listing.VerificationStatus.PENDING
                        listing.verified_at = None
                        listing.verified_by = None
                        listing.save(update_fields=[
                            'verification_status', 'verified_at', 'verified_by',
                        ])
                    if listing.listing_type != Listing.TransactionType.SALE:
                        if listing.sale_review_status != Listing.SaleReviewStatus.NOT_REQUIRED:
                            listing.sale_review_status = Listing.SaleReviewStatus.NOT_REQUIRED
                            listing.save(update_fields=['sale_review_status'])
                    elif not request.user.is_hod and (listing_changed or uploaded_documents):
                        listing.sale_review_status = Listing.SaleReviewStatus.PENDING
                        listing.save(update_fields=['sale_review_status'])

                    # Process newly uploaded photos
                    files = photos_form.cleaned_data.get('photos') or []
                    has_existing_images = listing.images.exists()
                    for idx, file in enumerate(files):
                        ListingImage.objects.create(
                            listing=listing,
                            image=file,
                            is_primary=(not has_existing_images and idx == 0),
                            sort_order=listing.images.count() + idx
                        )
                    for file in uploaded_documents:
                        ListingDocument.objects.create(
                            listing=listing,
                            file=file,
                            title=file.name[:150],
                        )

                    ActivityLog.log(
                        actor=request.user,
                        action='LISTING_UPDATED',
                        details=f"Listing {listing.reference_code} was updated by {request.user.full_name}.",
                        request=request
                    )

                    messages.success(request, f"Listing '{listing.title}' updated successfully.")
                    if request.user.is_hod and listing.coordinator != request.user:
                        return redirect('catalog:hod_all_listings')
                    return redirect('catalog:coordinator_listings')
    else:
        listing_form = ListingForm(instance=listing)
        location_form = LocationForm(instance=location)
        photos_form = ListingPhotosUploadForm()
        documents_form = ListingDocumentsUploadForm()

    return render(request, 'coordinator/listing_form.html', {
        'listing': listing,
        'listing_form': listing_form,
        'location_form': location_form,
        'photos_form': photos_form,
        'documents_form': documents_form,
        'action_title': f'Edit Listing: {listing.reference_code}',
    })


@coordinator_plan_required
def coordinator_listing_status_update_view(request, listing_id):
    """
    Quick status transition view for coordinators.
    Allows changing status to: AVAILABLE, RESERVED, RENTED, SOLD, UNAVAILABLE, ARCHIVED.
    Validates ownership strictly.
    """
    if request.user.is_hod:
        listing = get_object_or_404(Listing, id=listing_id)
    else:
        listing = get_object_or_404(Listing, id=listing_id, coordinator=request.user)

    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in dict(Listing.Status.choices):
            old_status = listing.get_status_display()
            listing.status = new_status
            listing.status_changed_at = timezone.now()
            update_fields = ['status', 'status_changed_at']
            if new_status == Listing.Status.AVAILABLE:
                listing.availability_confirmed_at = timezone.now()
                listing.availability_confirmed_by = request.user
                update_fields.extend(['availability_confirmed_at', 'availability_confirmed_by'])
            listing.save(update_fields=update_fields)

            ActivityLog.log(
                actor=request.user,
                action='LISTING_STATUS_CHANGED',
                details=f"Listing {listing.reference_code} status changed from {old_status} to {listing.get_status_display()} by {request.user.full_name}.",
                request=request
            )
            messages.success(request, f"Status of {listing.reference_code} changed to {listing.get_status_display()}.")

    # Redirect back to referring page or listings list
    return redirect(safe_internal_redirect(request, 'catalog:coordinator_listings'))


@coordinator_plan_required
def coordinator_listing_delete_view(request, listing_id):
    """
    Confirmation flow for archiving a listing without destroying its history.
    Ensures coordinators only archive their own listings.
    """
    if request.user.is_hod:
        listing = get_object_or_404(Listing, id=listing_id)
    else:
        listing = get_object_or_404(Listing, id=listing_id)
        if listing.coordinator != request.user:
            messages.error(request, "Permission denied: You cannot delete another coordinator's listing.")
            raise PermissionDenied("You do not own this listing.")

    if request.method == 'POST':
        if listing.status != Listing.Status.ARCHIVED:
            old_status = listing.get_status_display()
            listing.status = Listing.Status.ARCHIVED
            listing.status_changed_at = timezone.now()
            listing.save(update_fields=['status', 'status_changed_at'])
            ActivityLog.log(
                actor=request.user,
                action='LISTING_ARCHIVED',
                details=(
                    f"Listing {listing.reference_code} ('{listing.title}') archived "
                    f"from {old_status} by {request.user.full_name}."
                ),
                request=request
            )
            messages.success(request, _("Listing %(title)s (%(reference)s) has been archived.") % {
                'title': listing.title,
                'reference': listing.reference_code,
            })
        else:
            messages.info(request, _("This listing is already archived."))
        if request.user.is_hod and listing.coordinator != request.user:
            return redirect('catalog:hod_all_listings')
        return redirect('catalog:coordinator_listings')

    return render(request, 'coordinator/listing_confirm_delete.html', {'listing': listing})


@coordinator_plan_required
def coordinator_image_delete_view(request, image_id):
    """Delete a specific image from a listing."""
    image = get_object_or_404(ListingImage, id=image_id)
    listing = image.listing

    # Permission check
    if not request.user.is_hod and listing.coordinator != request.user:
        raise PermissionDenied("You do not own this listing.")

    if request.method == 'POST':
        image.delete()
        messages.info(request, "Photograph removed.")

    return redirect('catalog:coordinator_listing_edit', listing_id=listing.id)
