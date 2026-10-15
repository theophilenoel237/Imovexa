from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.db import models
from django.utils import timezone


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
        HOD = 'HOD', 'Head of Department'
        COORDINATOR = 'COORDINATOR', 'Listing Coordinator'
        STAFF = 'STAFF', 'Customer Support Staff'

    class Status(models.TextChoices):
        PENDING_APPROVAL = 'PENDING', 'Pending Approval'
        ACTIVE = 'ACTIVE', 'Active'
        SUSPENDED = 'SUSPENDED', 'Suspended'
        REJECTED = 'REJECTED', 'Rejected'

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
    def can_manage_listings(self):
        return (self.is_hod or (self.is_coordinator and self.status == self.Status.ACTIVE and self.is_approved))

    def approve(self, hod_user):
        """Approve coordinator account by HOD."""
        self.is_approved = True
        self.status = self.Status.ACTIVE
        self.approved_by = hod_user
        self.approved_at = timezone.now()
        self.rejection_reason = ''
        self.save(update_fields=['is_approved', 'status', 'approved_by', 'approved_at', 'rejection_reason'])

    def reject(self, hod_user, reason=''):
        """Reject coordinator account by HOD."""
        self.is_approved = False
        self.status = self.Status.REJECTED
        self.approved_by = hod_user
        self.rejection_reason = reason
        self.save(update_fields=['is_approved', 'status', 'approved_by', 'rejection_reason'])

    def suspend(self, hod_user, reason=''):
        """Suspend an account."""
        self.status = self.Status.SUSPENDED
        self.rejection_reason = reason
        self.save(update_fields=['status', 'rejection_reason'])

    def reactivate(self, hod_user):
        """Reactivate a suspended account."""
        self.status = self.Status.ACTIVE
        self.rejection_reason = ''
        self.save(update_fields=['status', 'rejection_reason'])
