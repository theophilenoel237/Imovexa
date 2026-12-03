from functools import wraps
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.shortcuts import redirect
from .models import CustomUser


def _is_active_hod(user):
    return (
        user.is_hod
        and user.is_active
        and user.status == CustomUser.Status.ACTIVE
    )


def hod_required(view_func):
    """
    Decorator for views that require Head of Department (HOD) privileges.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in to access the HOD administration area.")
            return redirect('accounts:login')
        
        if not _is_active_hod(request.user):
            messages.error(request, "Access restricted. You must be the Head of Department to view this page.")
            raise PermissionDenied("HOD privilege required.")
            
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def coordinator_required(view_func):
    """
    Decorator for views that require an approved and active Coordinator or HOD.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in to access your coordinator workspace.")
            return redirect('accounts:login')
        
        # HOD can access coordinator workspace
        if request.user.is_hod:
            if not _is_active_hod(request.user):
                raise PermissionDenied("Active HOD account required.")
            return view_func(request, *args, **kwargs)
            
        if not request.user.is_coordinator:
            messages.error(request, "Access restricted to authorized coordinators.")
            raise PermissionDenied("Coordinator privilege required.")

        if not request.user.is_active:
            raise PermissionDenied("Active coordinator account required.")
            
        if request.user.status == CustomUser.Status.PENDING_APPROVAL or not request.user.is_approved:
            messages.warning(request, "Your account is still pending approval by the Head of Department.")
            return redirect('accounts:approval_pending')
            
        if request.user.status != CustomUser.Status.ACTIVE:
            messages.error(request, f"Your coordinator account is currently {request.user.get_status_display().lower()}. Please contact the administrator.")
            return redirect('accounts:account_inactive')
            
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def coordinator_plan_required(view_func):
    """Require a coordinator to have an unexpired trial or verified subscription."""
    @wraps(view_func)
    @coordinator_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_hod and not request.user.can_manage_listings:
            messages.warning(request, "Your trial or subscription has expired. Renew to continue managing listings.")
            return redirect('accounts:subscriptions')
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def staff_or_hod_required(view_func):
    """
    Decorator for views dealing with customer inquiries and appointment management.
    Accessible to HOD, assigned Support Staff, or active Coordinators.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in to access customer inquiries.")
            return redirect('accounts:login')
            
        if request.user.is_hod:
            if not _is_active_hod(request.user):
                raise PermissionDenied("Active HOD account required.")
            return view_func(request, *args, **kwargs)
            
        if (
            request.user.is_coordinator
            and request.user.is_active
            and request.user.is_approved
            and request.user.status == CustomUser.Status.ACTIVE
        ):
            if not request.user.can_manage_listings:
                messages.warning(request, "Your trial or subscription has expired. Customer contact is unavailable.")
                return redirect('dashboard:coordinator_dashboard')
            return view_func(request, *args, **kwargs)

        if (
            request.user.is_support_staff
            and request.user.is_active
            and request.user.status == CustomUser.Status.ACTIVE
        ):
            return view_func(request, *args, **kwargs)
            
        messages.error(request, "You do not have permission to handle customer communications.")
        raise PermissionDenied("Staff or HOD privilege required.")
    return _wrapped_view


def support_staff_required(view_func):
    """Require an active support-staff account, excluding HODs and coordinators."""
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, "Please log in to access the support staff dashboard.")
            return redirect('accounts:login')

        if (
            request.user.is_support_staff
            and request.user.is_active
            and request.user.status == CustomUser.Status.ACTIVE
        ):
            return view_func(request, *args, **kwargs)

        messages.error(request, "Access restricted to active support staff.")
        raise PermissionDenied("Active support staff privilege required.")
    return _wrapped_view
