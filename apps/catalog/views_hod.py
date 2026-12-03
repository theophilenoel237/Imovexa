from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone
from django.utils.translation import gettext as _
from django.core.paginator import Paginator
from django.http import FileResponse
from django.views.decorators.http import require_POST
import mimetypes
import os

from .models import Listing, ListingDocument, Category, SubCategory
from .forms import CategoryForm, SubCategoryForm
from apps.accounts.models import CustomUser
from apps.accounts.permissions import hod_required
from apps.core.models import ActivityLog
from apps.core.network import safe_internal_redirect


@hod_required
def hod_all_listings_view(request):
    """
    HOD View: Oversee every listing across all coordinators in the platform.
    Filter by coordinator, category, status, and search term.
    """
    status_filter = request.GET.get('status', 'all')
    coordinator_id = request.GET.get('coordinator', '')
    category_id = request.GET.get('category', '')
    q = request.GET.get('q', '').strip()

    listings = Listing.objects.select_related('coordinator', 'category', 'subcategory', 'location').prefetch_related('images', 'documents').order_by('-created_at')

    if status_filter != 'all':
        listings = listings.filter(status=status_filter.upper())

    if coordinator_id:
        listings = listings.filter(coordinator_id=coordinator_id)

    if category_id:
        listings = listings.filter(category_id=category_id)

    if q:
        listings = listings.filter(title__icontains=q) | listings.filter(reference_code__icontains=q)

    # Coordinators and categories for filters
    coordinators = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR).order_by('full_name')
    categories = Category.objects.all().order_by('name')

    # Pagination
    paginator = Paginator(listings, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Global counts
    stats = {
        'total': Listing.objects.count(),
        'available': Listing.objects.filter(status=Listing.Status.AVAILABLE).count(),
        'rented': Listing.objects.filter(status=Listing.Status.RENTED).count(),
        'sold': Listing.objects.filter(status=Listing.Status.SOLD).count(),
        'reserved': Listing.objects.filter(status=Listing.Status.RESERVED).count(),
        'draft': Listing.objects.filter(status=Listing.Status.DRAFT).count(),
        'unavailable': Listing.objects.filter(status=Listing.Status.UNAVAILABLE).count(),
        'archived': Listing.objects.filter(status=Listing.Status.ARCHIVED).count(),
    }

    return render(request, 'hod/all_listings.html', {
        'page_obj': page_obj,
        'stats': stats,
        'coordinators': coordinators,
        'categories': categories,
        'selected_status': status_filter,
        'selected_coordinator': coordinator_id,
        'selected_category': category_id,
        'selected_q': q,
        'pending_sale_reviews': Listing.objects.filter(
            listing_type=Listing.TransactionType.SALE,
            sale_review_status__in=[Listing.SaleReviewStatus.PENDING, Listing.SaleReviewStatus.REJECTED],
        ).exclude(
            status=Listing.Status.ARCHIVED,
        ).select_related('coordinator').prefetch_related('documents').order_by('-created_at'),
    })


@hod_required
@require_POST
def hod_listing_toggle_featured_view(request, listing_id):
    """Toggle a listing as featured on the public homepage."""
    listing = get_object_or_404(Listing, id=listing_id)
    listing.is_featured = not listing.is_featured
    listing.save(update_fields=['is_featured'])

    state = "featured" if listing.is_featured else "unfeatured"
    ActivityLog.log(
        actor=request.user,
        action='LISTING_FEATURE_TOGGLE',
        details=f"HOD set listing {listing.reference_code} to {state}.",
        request=request
    )
    messages.success(request, f"Listing {listing.reference_code} is now {state}.")
    return redirect(safe_internal_redirect(request, 'catalog:hod_all_listings'))


@hod_required
@require_POST
def hod_listing_verification_view(request, listing_id):
    listing = get_object_or_404(Listing, id=listing_id)
    decision = request.POST.get('decision')
    if decision == 'verify':
        listing.verification_status = Listing.VerificationStatus.VERIFIED
        listing.verified_at = timezone.now()
        listing.verified_by = request.user
        listing.save(update_fields=['verification_status', 'verified_at', 'verified_by'])
        ActivityLog.log(
            actor=request.user,
            action='LISTING_VERIFIED',
            details=f"HOD verified listing {listing.reference_code}.",
            request=request,
        )
        messages.success(request, _("Listing %(reference)s is now verified.") % {
            'reference': listing.reference_code,
        })
    elif decision == 'reject':
        listing.verification_status = Listing.VerificationStatus.REJECTED
        listing.verified_at = timezone.now()
        listing.verified_by = request.user
        listing.save(update_fields=['verification_status', 'verified_at', 'verified_by'])
        ActivityLog.log(
            actor=request.user,
            action='LISTING_VERIFICATION_REJECTED',
            details=f"HOD rejected verification for listing {listing.reference_code}.",
            request=request,
        )
        messages.warning(request, _("Verification was rejected for listing %(reference)s.") % {
            'reference': listing.reference_code,
        })
    else:
        messages.error(request, _("Unknown verification decision."))
    return redirect(safe_internal_redirect(request, 'catalog:hod_all_listings'))


@hod_required
def hod_listing_review_view(request, listing_id):
    listing = get_object_or_404(Listing, id=listing_id, listing_type=Listing.TransactionType.SALE)
    if listing.status == Listing.Status.ARCHIVED:
        messages.error(request, _("Archived listings cannot be reviewed for publication."))
        return redirect('catalog:hod_all_listings')

    if request.method == 'POST':
        decision = request.POST.get('decision')
        if decision == 'approve':
            if not listing.documents.exists():
                messages.error(request, "Add and review at least one supporting document before approving this sale listing.")
                return redirect('catalog:hod_all_listings')
            listing.sale_review_status = Listing.SaleReviewStatus.APPROVED
            listing.status = Listing.Status.AVAILABLE
            listing.status_changed_at = timezone.now()
            listing.save(update_fields=['sale_review_status', 'status', 'status_changed_at'])
            ActivityLog.log(
                actor=request.user,
                action='SALE_LISTING_APPROVED',
                details=f"HOD approved sale listing {listing.reference_code} for publication.",
                request=request,
            )
            messages.success(request, f"Sale listing {listing.reference_code} is approved and visible.")
        elif decision == 'request_changes':
            listing.sale_review_status = Listing.SaleReviewStatus.REJECTED
            listing.save(update_fields=['sale_review_status'])
            ActivityLog.log(
                actor=request.user,
                action='SALE_LISTING_CHANGES_REQUESTED',
                details=f"HOD requested clarification on sale listing {listing.reference_code}.",
                request=request,
            )
            messages.success(request, "The listing was returned for clarification. Use administrator messaging to contact its coordinator.")
        else:
            messages.error(request, "Unknown sale listing review decision.")
        return redirect('catalog:hod_all_listings')
    return redirect('catalog:hod_all_listings')


@hod_required
def hod_listing_document_view(request, document_id):
    document = get_object_or_404(ListingDocument.objects.select_related('listing'), id=document_id)
    file_handle = document.file.open('rb')
    content_type = mimetypes.guess_type(os.path.basename(document.file.name))[0] or 'application/octet-stream'
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=os.path.basename(document.file.name),
        content_type=content_type,
    )


# ==========================================
# Category & Subcategory Administration
# ==========================================

@hod_required
def hod_categories_list_view(request):
    """List all categories and subcategories with creation form."""
    categories = Category.objects.prefetch_related('subcategories').all()
    category_form = CategoryForm()
    subcategory_form = SubCategoryForm()

    if request.method == 'POST':
        if 'create_category' in request.POST:
            category_form = CategoryForm(request.POST)
            if category_form.is_valid():
                cat = category_form.save()
                ActivityLog.log(actor=request.user, action='CATEGORY_CREATED', details=f"Created category {cat.name}", request=request)
                messages.success(request, f"Category '{cat.name}' created.")
                return redirect('catalog:hod_categories')
        elif 'create_subcategory' in request.POST:
            subcategory_form = SubCategoryForm(request.POST)
            if subcategory_form.is_valid():
                sub = subcategory_form.save()
                ActivityLog.log(actor=request.user, action='SUBCATEGORY_CREATED', details=f"Created subcategory {sub.name}", request=request)
                messages.success(request, f"Subcategory '{sub.name}' added to {sub.category.name}.")
                return redirect('catalog:hod_categories')

    return render(request, 'hod/categories_list.html', {
        'categories': categories,
        'category_form': category_form,
        'subcategory_form': subcategory_form,
    })


@hod_required
def hod_category_edit_view(request, category_id):
    """Edit a main category."""
    category = get_object_or_404(Category, id=category_id)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            messages.success(request, f"Category '{category.name}' updated.")
            return redirect('catalog:hod_categories')
    else:
        form = CategoryForm(instance=category)
    return render(request, 'hod/category_form.html', {'form': form, 'category': category})
