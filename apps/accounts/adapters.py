import hashlib
import hmac

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core.models import ActivityLog
from apps.core.network import get_client_ip
from .models import CustomUser, RegistrationFingerprint


class ImovexaAccountAdapter(DefaultAccountAdapter):
    def login(self, request, user):
        super().login(request, user)
        ActivityLog.log(
            actor=user,
            action='USER_LOGIN',
            details=f"User {user.full_name} logged in ({user.get_role_display()}).",
            request=request,
        )


class ImovexaSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return (
            sociallogin.account.provider == 'google'
            and settings.GOOGLE_OAUTH_ENABLED
        )

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        email = (data.get('email') or user.email or '').strip()
        if email:
            user.email = email.lower()
        full_name = ' '.join(
            part.strip()
            for part in (data.get('first_name', ''), data.get('last_name', ''))
            if part and part.strip()
        )
        user.full_name = (
            full_name
            or (data.get('name') or '').strip()
            or user.email.partition('@')[0]
        )
        return user

    def save_user(self, request, sociallogin, form=None):
        user = sociallogin.user
        now = timezone.now()
        user.role = CustomUser.Role.COORDINATOR
        user.status = CustomUser.Status.ACTIVE
        user.is_approved = True
        user.approved_at = now
        user.trial_started_at = now
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False

        try:
            with transaction.atomic():
                user = super().save_user(request, sociallogin, form)
        except IntegrityError:
            messages.error(
                request,
                _(
                    'Google sign-in could not create an account. If you already have an '
                    'Imovexa account, sign in to it or contact support.'
                ),
            )
            raise ImmediateHttpResponse(redirect('accounts:login'))

        remote_ip = get_client_ip(request)
        if remote_ip:
            ip_hash = hmac.new(
                settings.SECRET_KEY.encode(),
                remote_ip.encode(),
                hashlib.sha256,
            ).hexdigest()
            prior_matches = RegistrationFingerprint.objects.filter(
                ip_hash=ip_hash,
            ).count()
            user.registration_ip_hash = ip_hash
            user.save(update_fields=['registration_ip_hash'])
            RegistrationFingerprint.objects.create(user=user, ip_hash=ip_hash)
            if prior_matches:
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
            details=(
                f"Coordinator {user.full_name} ({user.email}) registered through Google "
                "and activated automatically."
            ),
            request=request,
        )
        return user

    def pre_social_login(self, request, sociallogin):
        user = sociallogin.user
        if not sociallogin.is_existing:
            if sociallogin.account.provider == 'google':
                verified_email = next(
                    (
                        address.email
                        for address in sociallogin.email_addresses
                        if address.verified
                    ),
                    None,
                )
                if not verified_email:
                    messages.error(
                        request,
                        _('Google sign-in requires a verified email address.'),
                    )
                    raise ImmediateHttpResponse(redirect('accounts:login'))

                if CustomUser.objects.filter(email__iexact=verified_email).exists():
                    messages.error(
                        request,
                        _(
                            'An Imovexa account already uses this email address. '
                            'Sign in with that account first.'
                        ),
                    )
                    raise ImmediateHttpResponse(redirect('accounts:login'))
            return

        if not user.is_active:
            messages.error(
                request,
                _('This account is inactive. Please contact the administrator.'),
            )
            raise ImmediateHttpResponse(redirect('accounts:account_inactive'))

        if user.is_coordinator:
            if user.status == CustomUser.Status.PENDING_APPROVAL or not user.is_approved:
                messages.error(
                    request,
                    _('Your coordinator account is currently pending approval by the Head of Department (HOD).'),
                )
                raise ImmediateHttpResponse(redirect('accounts:approval_pending'))
            if user.status == CustomUser.Status.SUSPENDED:
                messages.error(
                    request,
                    _('Your coordinator account has been suspended. Please contact the Head of Department.'),
                )
                raise ImmediateHttpResponse(redirect('accounts:account_inactive'))
            if user.status == CustomUser.Status.REJECTED:
                messages.error(
                    request,
                    _('Your coordinator application was rejected. Please contact support.'),
                )
                raise ImmediateHttpResponse(redirect('accounts:account_inactive'))

        authenticated_email = getattr(
            sociallogin,
            '_did_authenticate_by_email',
            None,
        )
        if (
            authenticated_email
            and authenticated_email.casefold() == user.email.casefold()
        ):
            self._mark_existing_email_verified(request, user, authenticated_email)

    def _mark_existing_email_verified(self, request, user, email):
        if (
            CustomUser.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
            or EmailAddress.objects.filter(email__iexact=email).exclude(user=user).exists()
        ):
            messages.error(
                request,
                _('This Google account could not be linked safely. Please contact support.'),
            )
            raise ImmediateHttpResponse(redirect('accounts:login'))

        address = EmailAddress.objects.filter(
            user=user,
            email__iexact=email,
        ).first()
        if address:
            if not address.verified or address.email != email:
                address.email = email
                address.verified = True
                address.save(update_fields=['email', 'verified'])
            return

        EmailAddress.objects.create(
            user=user,
            email=email,
            verified=True,
            primary=not EmailAddress.objects.filter(user=user, primary=True).exists(),
        )
