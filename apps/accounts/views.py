from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.utils import timezone
from django.db.models import Count

from .models import CustomUser
from .forms import CoordinatorRegistrationForm, LoginForm, UserProfileForm, CoordinatorApprovalActionForm
from .permissions import hod_required
from apps.core.models import ActivityLog


def register_coordinator_view(request):
    """
    Public registration page for prospective coordinators.
    Creates account with PENDING_APPROVAL status.
    """
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        form = CoordinatorRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            ActivityLog.log(
                actor=user,
                action='COORDINATOR_REGISTERED',
                details=f"Prospective coordinator {user.full_name} ({user.email}) registered.",
                request=request
            )
            messages.success(
                request,
                "Your registration request has been submitted successfully! "
                "The Head of Department will review and approve your account before you can log in."
            )
            return redirect('accounts:approval_pending')
    else:
        form = CoordinatorRegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def approval_pending_view(request):
    """Informational page for newly registered or pending coordinators."""
    return render(request, 'accounts/approval_pending.html')


def account_inactive_view(request):
    """Page displayed when an account is suspended or rejected."""
    return render(request, 'accounts/account_inactive.html')


def login_view(request):
    """Secure login view for HOD, Coordinators, and Staff."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            user = form.get_user()
            if user:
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
                if next_url:
                    return redirect(next_url)
                if user.is_hod:
                    return redirect('dashboard:hod_dashboard')
                elif user.is_coordinator:
                    return redirect('dashboard:coordinator_dashboard')
                else:
                    return redirect('dashboard:home')
    else:
        form = LoginForm()

    return render(request, 'accounts/login.html', {'form': form})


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
                profile_form.save()
                ActivityLog.log(
                    actor=request.user,
                    action='PROFILE_UPDATED',
                    details=f"User {request.user.full_name} updated their profile.",
                    request=request
                )
                messages.success(request, "Your profile details have been updated.")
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
                messages.success(request, "Your password has been changed successfully.")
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

    # Annotate with listing counts
    coordinators = coordinators.annotate(
        total_listings=Count('listings', distinct=True),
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
    HOD View: Review a specific coordinator's application, details,
    listings, and perform approval/rejection/suspension.
    """
    coordinator = get_object_or_404(CustomUser, id=user_id, role=CustomUser.Role.COORDINATOR)
    listings = coordinator.listings.all().order_by('-created_at')[:10]
    action_form = CoordinatorApprovalActionForm()

    if request.method == 'POST':
        action_form = CoordinatorApprovalActionForm(request.POST)
        if action_form.is_valid():
            action = action_form.cleaned_data['action']
            reason = action_form.cleaned_data['reason']

            if action == 'approve':
                coordinator.approve(hod_user=request.user)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_APPROVED',
                    details=f"HOD approved coordinator {coordinator.full_name} ({coordinator.email}).",
                    request=request
                )
                messages.success(request, f"Coordinator {coordinator.full_name} has been approved and activated.")
            elif action == 'reject':
                coordinator.reject(hod_user=request.user, reason=reason)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_REJECTED',
                    details=f"HOD rejected coordinator {coordinator.full_name}. Reason: {reason}",
                    request=request
                )
                messages.warning(request, f"Coordinator {coordinator.full_name}'s application was rejected.")
            elif action == 'suspend':
                coordinator.suspend(hod_user=request.user, reason=reason)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_SUSPENDED',
                    details=f"HOD suspended coordinator {coordinator.full_name}. Reason: {reason}",
                    request=request
                )
                messages.warning(request, f"Coordinator {coordinator.full_name}'s account has been suspended.")
            elif action == 'reactivate':
                coordinator.reactivate(hod_user=request.user)
                ActivityLog.log(
                    actor=request.user,
                    action='COORDINATOR_REACTIVATED',
                    details=f"HOD reactivated coordinator {coordinator.full_name}.",
                    request=request
                )
                messages.success(request, f"Coordinator {coordinator.full_name}'s account has been reactivated.")

            return redirect('accounts:hod_coordinator_detail', user_id=coordinator.id)

    return render(request, 'hod/coordinator_detail.html', {
        'coordinator': coordinator,
        'listings': listings,
        'action_form': action_form,
    })
