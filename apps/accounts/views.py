import hashlib
import hmac
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.db.models import Avg, Count, OuterRef, Subquery, IntegerField, Value, Q
from django.db.models.functions import Coalesce
from django.conf import settings
from django.db import transaction

from .models import (
    CustomUser, CoordinatorConversation, CoordinatorMessage, PlanSubscription,
    RegistrationFingerprint,
)
from .forms import (
    CoordinatorRegistrationForm, LoginForm, UserProfileForm,
    CoordinatorApprovalActionForm, SubscriptionRequestForm, CoordinatorMessageForm,
)
from .permissions import hod_required, coordinator_required
from apps.core.models import ActivityLog
from apps.core.network import get_client_ip
from apps.core.rate_limit import is_rate_limited, rate_limit_key, record_rate_limit_attempt, reset_rate_limit


def _hash_ip(ip_address):
    return hmac.new(
        settings.SECRET_KEY.encode(),
        ip_address.encode(),
        hashlib.sha256,
    ).hexdigest()


def register_coordinator_view(request):
    """
    Public registration page for coordinators.
    Creates an active, approved coordinator account immediately without HOD approval.
    """
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        form = CoordinatorRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            remote_ip = get_client_ip(request)
            if remote_ip:
                ip_hash = _hash_ip(remote_ip)
                prior_matches = RegistrationFingerprint.objects.filter(ip_hash=ip_hash).count()
                user.registration_ip_hash = ip_hash
                user.save(update_fields=['registration_ip_hash'])
                RegistrationFingerprint.objects.create(user=user, ip_hash=ip_hash)
                if prior_matches > 0:
                    ActivityLog.log(
                        actor=user,
                        action='DUPLICATE_IP_REGISTRATION',
                        details=(
                            f"Potential repeat registration detected for {user.email}: "
                            f"{prior_matches} prior registration(s) share the same IP fingerprint."
                        ),
                        request=request,
                    )
            ActivityLog.log(
                actor=user,
                action='COORDINATOR_REGISTERED',
                details=f"Coordinator {user.full_name} ({user.email}) registered and activated automatically.",
                request=request
            )
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(
                request,
                _("Welcome, %(name)s! Your coordinator account has been created and activated.") % {'name': user.full_name}
            )
            return redirect('dashboard:coordinator_dashboard')
    else:
        form = CoordinatorRegistrationForm()

    return render(request, 'accounts/register.html', {
        'form': form,
        'google_oauth_enabled': settings.GOOGLE_OAUTH_ENABLED,
    })


def approval_pending_view(request):
    """Informational page for newly registered or pending coordinators."""
    return render(request, 'accounts/approval_pending.html')


def account_inactive_view(request):
    """Page displayed when an account is suspended or rejected."""
    return render(request, 'accounts/account_inactive.html')


@require_POST
def google_auth_not_configured_view(request):
    """Provide a clear response when Google credentials are not configured."""
    messages.error(
        request,
        _("Google sign-in is not configured on this server yet."),
    )
    if request.POST.get('source') == 'register':
        return redirect('accounts:register')
    return redirect('accounts:login')


def login_view(request):
    """Secure login view for HOD, Coordinators, and Staff."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().casefold()[:254]
        client_ip = get_client_ip(request)
        resolved_ip = client_ip or 'unknown'
        attempt_key = rate_limit_key('login', resolved_ip, email)
        ip_attempt_key = rate_limit_key(
            'login-ip',
            resolved_ip,
        )
        form = LoginForm(request.POST)
        if is_rate_limited(attempt_key, 5) or is_rate_limited(ip_attempt_key, 10):
            form.add_error(None, _("Too many failed sign-in attempts. Please try again in 15 minutes."))
            return render(request, 'accounts/login.html', {
                'form': form,
                'google_oauth_enabled': settings.GOOGLE_OAUTH_ENABLED,
            }, status=429)

        if form.is_valid():
            user = form.get_user()
            if user:
                reset_rate_limit(attempt_key)
                reset_rate_limit(ip_attempt_key)
                login(request, user)
                ActivityLog.log(
                    actor=user,
                    action='USER_LOGIN',
                    details=f"User {user.full_name} logged in ({user.get_role_display()}).",
                    request=request
                )
                messages.success(request, f"Welcome back, {user.full_name}!")
                
                # Role-based redirection
                next_url = request.GET.get('next')
                if next_url and url_has_allowed_host_and_scheme(
                    next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)
                if user.is_hod:
                    return redirect('dashboard:hod_dashboard')
                elif user.is_coordinator:
                    return redirect('dashboard:coordinator_dashboard')
                else:
                    return redirect('dashboard:home')
            form.add_error(None, _("Invalid email or password."))

        record_rate_limit_attempt(attempt_key, 15 * 60)
        record_rate_limit_attempt(ip_attempt_key, 15 * 60)

    else:
        form = LoginForm()

    return render(request, 'accounts/login.html', {
        'form': form,
        'google_oauth_enabled': settings.GOOGLE_OAUTH_ENABLED,
    })


@require_POST
def logout_view(request):
    """Logs out user and redirects to public catalog."""
    if request.user.is_authenticated:
        ActivityLog.log(
            actor=request.user,
            action='USER_LOGOUT',
            details=f"User {request.user.full_name} logged out.",
            request=request
        )
        logout(request)
        messages.info(request, "You have been logged out successfully.")
    return redirect('catalog:home')


@login_required
def profile_view(request):
    """Profile editing and password change view."""
    profile_form = UserProfileForm(instance=request.user)
    password_form = PasswordChangeForm(request.user)

    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = UserProfileForm(request.POST, request.FILES, instance=request.user)
            if profile_form.is_valid():
                user = profile_form.save()
                # Refresh session auth hash to keep user logged in after email change
                update_session_auth_hash(request, user)
                ActivityLog.log(
                    actor=user,
                    action='PROFILE_UPDATED',
                    details=f"User {user.full_name} ({user.email}) updated their profile and account details.",
                    request=request
                )
                messages.success(request, _("Your account details and profile have been updated."))
                return redirect('accounts:profile')
        elif 'change_password' in request.POST:
            password_form = PasswordChangeForm(request.user, request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                ActivityLog.log(
                    actor=request.user,
                    action='PASSWORD_CHANGED',
                    details=f"User {request.user.full_name} changed their password.",
                    request=request
                )
                messages.success(request, _("Your password has been changed successfully."))
                return redirect('accounts:profile')

    return render(request, 'accounts/profile.html', {
        'profile_form': profile_form,
        'password_form': password_form,
    })


# ==========================================
# HOD Coordinator Administration Views
# ==========================================

@hod_required
def hod_coordinators_list_view(request):
    """
    HOD View: Oversee all coordinators and their approval statuses.
    Filter by status: all, pending, active, suspended, rejected.
    """
    status_filter = request.GET.get('status', 'all')
    coordinators = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR)

    if status_filter != 'all':
        coordinators = coordinators.filter(status=status_filter.upper())

    # Annotate with listing counts and IP matches
    fingerprint_counts = RegistrationFingerprint.objects.filter(
        ip_hash=OuterRef('registration_ip_hash'),
    ).values('ip_hash').annotate(total=Count('id')).values('total')[:1]
    coordinators = coordinators.annotate(
        total_listings=Count('listings', distinct=True),
        fingerprint_count=Coalesce(
            Subquery(fingerprint_counts, output_field=IntegerField()),
            Value(0),
        ),
    ).order_by('-created_at')

    status_counts = {
        'all': CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR).count(),
        'pending': CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.PENDING_APPROVAL).count(),
        'active': CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.ACTIVE).count(),
        'suspended': CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.SUSPENDED).count(),
        'rejected': CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR, status=CustomUser.Status.REJECTED).count(),
    }

    return render(request, 'hod/coordinators_list.html', {
        'coordinators': coordinators,
        'status_filter': status_filter,
        'status_counts': status_counts,
    })


@hod_required
def hod_coordinator_detail_view(request, user_id):
    """
    HOD View: Review a specific coordinator or staff agent account, details,
    listings, customer ratings, IP registration matches, and perform approval/rejection/suspension.
    """
    coordinator = get_object_or_404(CustomUser, id=user_id)
    listings = coordinator.listings.all().order_by('-created_at')[:10]
    assigned_inquiries = coordinator.assigned_inquiries.select_related('listing').order_by('-created_at')[:10]
    ratings = coordinator.customer_ratings.filter(submitted_at__isnull=False).select_related('inquiry')
    rating_summary = ratings.aggregate(average=Avg('score'), total=Count('id'))
    fingerprint_count = (
        RegistrationFingerprint.objects.filter(ip_hash=coordinator.registration_ip_hash).count()
        if coordinator.registration_ip_hash else 0
    )
    action_form = CoordinatorApprovalActionForm(target=coordinator)

    if request.method == 'POST':
        submitted_action = request.POST.get('action')
        if coordinator.is_hod or (
            submitted_action in ('approve', 'reject')
            and not coordinator.is_coordinator
        ):
            raise PermissionDenied("This account role cannot be changed through coordinator management.")

        action_form = CoordinatorApprovalActionForm(request.POST, target=coordinator)
        if action_form.is_valid():
            action = action_form.cleaned_data['action']
            reason = action_form.cleaned_data['reason']

            if coordinator.id == request.user.id and action in ('reject', 'suspend'):
                messages.error(request, "You cannot suspend or reject your own administrator account.")
                return redirect('accounts:hod_account_detail', user_id=coordinator.id)

            if action == 'approve':
                coordinator.approve(hod_user=request.user)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_APPROVED',
                    details=f"HOD approved account {coordinator.full_name} ({coordinator.email}).",
                    request=request
                )
                messages.success(request, f"Account {coordinator.full_name} has been approved and activated.")
            elif action == 'reject':
                coordinator.reject(hod_user=request.user, reason=reason)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_REJECTED',
                    details=f"HOD rejected account {coordinator.full_name}. Reason: {reason}",
                    request=request
                )
                messages.warning(request, f"Account {coordinator.full_name}'s application was rejected.")
            elif action == 'suspend':
                coordinator.suspend(hod_user=request.user, reason=reason)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_SUSPENDED',
                    details=f"HOD suspended account {coordinator.full_name}. Reason: {reason}",
                    request=request
                )
                messages.warning(request, f"Account {coordinator.full_name} has been suspended.")
            elif action == 'reactivate':
                try:
                    coordinator.reactivate(hod_user=request.user)
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])
                    return redirect('accounts:hod_account_detail', user_id=coordinator.id)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_REACTIVATED',
                    details=f"HOD reactivated account {coordinator.full_name}.",
                    request=request
                )
                messages.success(request, f"Account {coordinator.full_name} has been reactivated.")

            return redirect('accounts:hod_coordinator_detail', user_id=coordinator.id)

    return render(request, 'hod/coordinator_detail.html', {
        'coordinator': coordinator,
        'listings': listings,
        'assigned_inquiries': assigned_inquiries,
        'ratings': ratings[:10],
        'rating_average': rating_summary['average'],
        'rating_total': rating_summary['total'],
        'fingerprint_count': fingerprint_count,
        'action_form': action_form,
        'can_manage_account': bool(action_form.fields['action'].choices),
    })


@hod_required
def hod_accounts_list_view(request):
    role_filter = request.GET.get('role', 'all')
    status_filter = request.GET.get('status', 'all')
    q = request.GET.get('q', '').strip()

    fingerprint_counts = RegistrationFingerprint.objects.filter(
        ip_hash=OuterRef('registration_ip_hash'),
    ).values('ip_hash').annotate(total=Count('id')).values('total')[:1]
    users = CustomUser.objects.annotate(
        fingerprint_count=Coalesce(
            Subquery(fingerprint_counts, output_field=IntegerField()),
            Value(0),
        ),
        listings_count=Count('listings', distinct=True),
        avg_rating=Avg('customer_ratings__score', filter=Q(customer_ratings__submitted_at__isnull=False)),
    )
    if role_filter != 'all':
        users = users.filter(role=role_filter.upper())
    if status_filter != 'all':
        users = users.filter(status=status_filter.upper())
    if q:
        users = users.filter(
            Q(full_name__icontains=q)
            | Q(email__icontains=q)
            | Q(agency_name__icontains=q)
            | Q(phone_number__icontains=q)
        )

    users = users.order_by('-created_at')
    return render(request, 'hod/accounts_list.html', {
        'accounts': users,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'selected_q': q,
    })


@coordinator_required
def subscriptions_view(request):
    form = SubscriptionRequestForm()
    if request.method == 'POST':
        form = SubscriptionRequestForm(request.POST)
        if form.is_valid():
            if PlanSubscription.objects.filter(
                coordinator=request.user,
                status=PlanSubscription.Status.PENDING,
            ).exists():
                messages.warning(request, "You already have a payment awaiting administrator verification.")
            else:
                subscription = form.save(commit=False)
                subscription.coordinator = request.user
                subscription.amount = subscription.price
                subscription.save()
                messages.success(request, "Your payment details were submitted for administrator verification.")
                return redirect('accounts:subscriptions')

    return render(request, 'accounts/subscriptions.html', {
        'form': form,
        'subscriptions': request.user.subscriptions.all(),
    })


@hod_required
def hod_subscriptions_view(request):
    subscriptions = PlanSubscription.objects.select_related('coordinator').all()
    if request.method == 'POST':
        subscription = get_object_or_404(PlanSubscription, id=request.POST.get('subscription_id'))
        action = request.POST.get('action')
        if action == 'verify':
            with transaction.atomic():
                PlanSubscription.objects.filter(
                    coordinator=subscription.coordinator,
                    status=PlanSubscription.Status.ACTIVE,
                ).update(status=PlanSubscription.Status.EXPIRED)
                subscription.activate(request.user)
            messages.success(request, f"{subscription.get_plan_display()} subscription activated for {subscription.coordinator.full_name}.")
        elif action == 'reject':
            subscription.status = PlanSubscription.Status.REJECTED
            subscription.verified_by = request.user
            subscription.save(update_fields=['status', 'verified_by'])
            messages.info(request, "The payment request was rejected.")
        else:
            messages.error(request, "Unknown subscription action.")
        return redirect('accounts:hod_subscriptions')
    return render(request, 'hod/subscriptions.html', {'subscriptions': subscriptions})


@hod_required
def hod_communications_list_view(request):
    conversations = CoordinatorConversation.objects.select_related('coordinator').annotate(
        messages_count=Count('messages')
    ).order_by('-updated_at')
    coordinators = CustomUser.objects.filter(role=CustomUser.Role.COORDINATOR).order_by('full_name')
    return render(request, 'hod/communications_list.html', {
        'conversations': conversations,
        'coordinators': coordinators,
    })


def coordinator_communication_view(request, user_id=None):
    if not request.user.is_authenticated:
        messages.warning(request, "Please log in to access administrator messages.")
        return redirect('accounts:login')

    if request.user.is_hod:
        if user_id is None:
            return redirect('accounts:hod_communications_list')
        coordinator = get_object_or_404(CustomUser, id=user_id, role=CustomUser.Role.COORDINATOR)
    elif request.user.is_coordinator:
        coordinator = request.user
    else:
        messages.error(request, "Only administrators and coordinators can use this conversation.")
        return redirect('catalog:home')

    conversation, _ = CoordinatorConversation.objects.get_or_create(coordinator=coordinator)
    form = CoordinatorMessageForm()
    if request.method == 'POST':
        form = CoordinatorMessageForm(request.POST)
        if form.is_valid():
            message = form.save(commit=False)
            message.conversation = conversation
            message.sender = request.user
            message.save()
            conversation.save(update_fields=['updated_at'])
            ActivityLog.log(
                actor=request.user,
                action='COORDINATOR_MESSAGE_SENT',
                details=f"Message sent in administrator-coordinator thread for {coordinator.full_name}.",
                request=request,
            )
            if request.user.is_hod:
                return redirect('accounts:coordinator_communication', user_id=coordinator.id)
            return redirect('accounts:my_communication')

    return render(request, 'accounts/coordinator_communication.html', {
        'coordinator': coordinator,
        'conversation': conversation,
        'thread_messages': conversation.messages.select_related('sender'),
        'form': form,
    })
