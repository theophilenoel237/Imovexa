from datetime import timedelta
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class CustomUserManager(BaseUserManager):
    """Custom user manager where email is the unique identifier for auth."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', CustomUser.Role.HOD)
        extra_fields.setdefault('status', CustomUser.Status.ACTIVE)
        extra_fields.setdefault('is_approved', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    User model for Imovexa with distinct role-based access:
    - HOD: Head of Department (Chief Administrator)
    - COORDINATOR: Property & Vehicle Listing Coordinator
    - STAFF: Customer Support & Inquiry Handling Staff
    """

    class Role(models.TextChoices):
        HOD = 'HOD', _('Head of Department')
        COORDINATOR = 'COORDINATOR', _('Listing Coordinator')
        STAFF = 'STAFF', _('Customer Support Staff')

    class Status(models.TextChoices):
        PENDING_APPROVAL = 'PENDING', _('Pending Approval')
        ACTIVE = 'ACTIVE', _('Active')
        SUSPENDED = 'SUSPENDED', _('Suspended')
        REJECTED = 'REJECTED', _('Rejected')

    email = models.EmailField('Email Address', unique=True, db_index=True)
    full_name = models.CharField('Full Name', max_length=255)
    phone_number = models.CharField('Phone Number', max_length=30, blank=True)
    whatsapp_number = models.CharField('WhatsApp Number', max_length=30, blank=True)
    
    role = models.CharField(
        'User Role',
        max_length=20,
        choices=Role.choices,
        default=Role.COORDINATOR
    )
    status = models.CharField(
        'Account Status',
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_APPROVAL
    )
    
    is_approved = models.BooleanField('Approved by HOD', default=False)
    approved_at = models.DateTimeField('Approved At', null=True, blank=True)
    approved_by = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_users',
        verbose_name='Approved By'
    )
    rejection_reason = models.TextField('Rejection / Suspension Reason', blank=True)
    trial_started_at = models.DateTimeField('Free Trial Started At', null=True, blank=True)
    registration_ip_hash = models.CharField(max_length=64, blank=True, db_index=True)
    
    agency_name = models.CharField('Agency / Branch Name', max_length=150, blank=True)
    bio = models.TextField('Bio / Description', blank=True)
    avatar = models.ImageField('Avatar', upload_to='avatars/', blank=True, null=True)

    is_active = models.BooleanField('Active', default=True)
    is_staff = models.BooleanField('Staff Status', default=False)
    created_at = models.DateTimeField('Registered At', default=timezone.now)
    updated_at = models.DateTimeField('Updated At', auto_now=True)

    objects = CustomUserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"

    @property
    def is_hod(self):
        return self.role == self.Role.HOD

    @property
    def is_coordinator(self):
        return self.role == self.Role.COORDINATOR

    @property
    def is_support_staff(self):
        return self.role == self.Role.STAFF

    @property
    def whatsapp_link_number(self):
        raw = (self.whatsapp_number or self.phone_number or '').strip()
        return ''.join(ch for ch in raw if ch.isdigit())

    @property
    def trial_ends_at(self):
        if not self.is_coordinator:
            return None
        trial_start = self.trial_started_at or self.approved_at or self.created_at
        return trial_start + timedelta(days=28)

    @property
    def active_subscription(self):
        now = timezone.now()
        return self.subscriptions.filter(
            status=PlanSubscription.Status.ACTIVE,
            starts_at__lte=now,
            ends_at__gt=now,
        ).order_by('-ends_at').first()

    @property
    def can_manage_listings(self):
        if self.is_hod:
            return True
        if not (self.is_coordinator and self.status == self.Status.ACTIVE and self.is_approved):
            return False
        if self.active_subscription is not None:
            return True
        now = timezone.now()
        trial_start = self.trial_started_at or self.approved_at or self.created_at
        return trial_start <= now < trial_start + timedelta(days=28)

    @property
    def listing_limit(self):
        if self.is_hod:
            return None
        subscription = self.active_subscription
        if subscription:
            return subscription.listing_limit
        now = timezone.now()
        trial_start = self.trial_started_at or self.approved_at or self.created_at
        return 2 if trial_start <= now < trial_start + timedelta(days=28) else 0

    @property
    def can_add_listing(self):
        if not self.can_manage_listings:
            return False
        limit = self.listing_limit
        return limit is None or self.listings.count() < limit

    @property
    def subscription_label(self):
        subscription = self.active_subscription
        if subscription:
            return subscription.get_plan_display()
        now = timezone.now()
        trial_start = self.trial_started_at or self.approved_at or self.created_at
        if self.is_coordinator and trial_start <= now < trial_start + timedelta(days=28):
            return _('Free trial')
        return _('Expired')

    @property
    def access_ends_at(self):
        subscription = self.active_subscription
        if subscription:
            return subscription.ends_at
        return self.trial_ends_at

    def approve(self, hod_user):
        """Approve coordinator account by HOD."""
        self.is_approved = True
        self.is_active = True
        self.status = self.Status.ACTIVE
        self.approved_by = hod_user
        self.approved_at = timezone.now()
        self.trial_started_at = self.approved_at
        self.rejection_reason = ''
        self.save(update_fields=['is_active', 'is_approved', 'status', 'approved_by', 'approved_at', 'trial_started_at', 'rejection_reason'])

    def reject(self, hod_user, reason=''):
        """Reject coordinator account by HOD."""
        self.is_approved = False
        self.is_active = False
        self.status = self.Status.REJECTED
        self.approved_by = hod_user
        self.rejection_reason = reason
        self.save(update_fields=['is_active', 'is_approved', 'status', 'approved_by', 'rejection_reason'])

    def suspend(self, hod_user, reason=''):
        """Suspend an account."""
        self.is_active = False
        self.status = self.Status.SUSPENDED
        self.rejection_reason = reason
        self.save(update_fields=['is_active', 'status', 'rejection_reason'])

    def reactivate(self, hod_user):
        """Reactivate a suspended account."""
        if self.is_hod:
            raise ValidationError(_('HOD accounts cannot be reactivated through coordinator account management.'))
        if self.status != self.Status.SUSPENDED:
            raise ValidationError(_('Only suspended accounts can be reactivated.'))
        if self.is_coordinator and not self.is_approved:
            raise ValidationError(_('A coordinator must already be approved before reactivation.'))
        self.is_active = True
        self.status = self.Status.ACTIVE
        self.rejection_reason = ''
        self.save(update_fields=['is_active', 'status', 'rejection_reason'])


class PlanSubscription(models.Model):
    class Plan(models.TextChoices):
        STANDARD = 'STANDARD', _('Standard')
        VIP = 'VIP', _('VIP')
        ANNUAL = 'ANNUAL', _('Annual')

    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Payment Verification Pending')
        ACTIVE = 'ACTIVE', _('Active')
        REJECTED = 'REJECTED', _('Rejected')
        EXPIRED = 'EXPIRED', _('Expired')

    class PaymentMethod(models.TextChoices):
        MTN_MOMO = 'MTN_MOMO', _('MTN MoMo')
        ORANGE_MONEY = 'ORANGE_MONEY', _('Orange Money')
        OTHER = 'OTHER', _('Other')

    coordinator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='subscriptions',
    )
    plan = models.CharField(max_length=12, choices=Plan.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    payment_reference = models.CharField(max_length=120)
    amount = models.PositiveIntegerField()
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_subscriptions',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    @property
    def listing_limit(self):
        return 10 if self.plan == self.Plan.STANDARD else None

    @property
    def price(self):
        return {
            self.Plan.STANDARD: 2000,
            self.Plan.VIP: 5000,
            self.Plan.ANNUAL: 35000,
        }[self.plan]

    @property
    def term_days(self):
        return 365 if self.plan == self.Plan.ANNUAL else 30

    def activate(self, administrator):
        now = timezone.now()
        self.status = self.Status.ACTIVE
        self.starts_at = now
        self.ends_at = now + timedelta(days=self.term_days)
        self.verified_by = administrator
        self.save(update_fields=['status', 'starts_at', 'ends_at', 'verified_by'])


class RegistrationFingerprint(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='registration_fingerprints',
    )
    ip_hash = models.CharField(max_length=64, db_index=True)
    registered_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-registered_at']
        indexes = [models.Index(fields=['ip_hash', 'registered_at'])]


class CoordinatorConversation(models.Model):
    coordinator = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='administrator_conversation',
        limit_choices_to={'role': CustomUser.Role.COORDINATOR},
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']


class CoordinatorMessage(models.Model):
    conversation = models.ForeignKey(
        CoordinatorConversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='coordinator_messages_sent',
    )
    message_text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at']
