import uuid
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from apps.catalog.models import Listing


class Inquiry(models.Model):
    """
    Customer inquiry submitted from a listing details page.
    Assigned by HOD to designated support staff or listing coordinator.
    """

    class Status(models.TextChoices):
        NEW = 'NEW', _('New / Unassigned')
        ASSIGNED = 'ASSIGNED', _('Assigned')
        IN_PROGRESS = 'IN_PROGRESS', _('In Progress')
        RESOLVED = 'RESOLVED', _('Resolved')
        CLOSED = 'CLOSED', _('Closed')

    class ContactChannel(models.TextChoices):
        WHATSAPP = 'WHATSAPP', _('WhatsApp')
        PHONE_CALL = 'CALL', _('Phone Call')
        EMAIL = 'EMAIL', _('Email')

    reference_number = models.CharField(
        max_length=30,
        unique=True,
        db_index=True,
        help_text='Unique reference code e.g. INQ-2026-0042'
    )
    listing = models.ForeignKey(
        Listing,
        on_delete=models.CASCADE,
        related_name='inquiries',
        verbose_name='Property / Vehicle'
    )

    # Customer Contact Info
    customer_name = models.CharField('Customer Full Name', max_length=150)
    customer_phone = models.CharField('Phone / WhatsApp Number', max_length=30)
    customer_email = models.EmailField('Email Address', blank=True)
    preferred_channel = models.CharField(
        'Preferred Contact Channel',
        max_length=15,
        choices=ContactChannel.choices,
        default=ContactChannel.WHATSAPP
    )
    message = models.TextField('Customer Message')

    # Central HOD Assignment
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_inquiries',
        verbose_name='Assigned Staff / Coordinator'
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='inquiries_assigned_by',
        verbose_name='Assigned By'
    )
    assigned_at = models.DateTimeField('Assigned At', null=True, blank=True)

    status = models.CharField(
        'Inquiry Status',
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Customer Inquiry'
        verbose_name_plural = 'Customer Inquiries'
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        if not self.reference_number:
            code = uuid.uuid4().hex[:6].upper()
            self.reference_number = f"INQ-{timezone.now().year}-{code}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.reference_number}] {self.customer_name} on {self.listing.reference_code}"

    def assign(self, staff_user, hod_user):
        """Assign inquiry to a specific staff member or coordinator."""
        self.assigned_to = staff_user
        self.assigned_by = hod_user
        self.assigned_at = timezone.now()
        if self.status == self.Status.NEW:
            self.status = self.Status.ASSIGNED
        self.save(update_fields=['assigned_to', 'assigned_by', 'assigned_at', 'status', 'updated_at'])


class InquiryMessage(models.Model):
    """
    Message or internal note inside an inquiry thread.
    """
    inquiry = models.ForeignKey(Inquiry, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='inquiry_messages'
    )
    message_text = models.TextField('Message Content')
    is_internal_note = models.BooleanField(
        'Internal Staff Note',
        default=False,
        help_text='If checked, this note is only visible to administrative staff'
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Inquiry Message'
        verbose_name_plural = 'Inquiry Messages'

    def __str__(self):
        sender_name = self.sender.full_name if self.sender else "Customer"
        return f"Message by {sender_name} on {self.created_at.strftime('%Y-%m-%d %H:%M')}"


class Appointment(models.Model):
    """
    Scheduled property or vehicle visit requested by a customer.
    """
    class Status(models.TextChoices):
        REQUESTED = 'REQUESTED', _('Visit Requested')
        CONFIRMED = 'CONFIRMED', _('Visit Confirmed')
        RESCHEDULED = 'RESCHEDULED', _('Rescheduled')
        COMPLETED = 'COMPLETED', _('Completed')
        CANCELLED = 'CANCELLED', _('Cancelled')

    inquiry = models.OneToOneField(Inquiry, on_delete=models.CASCADE, related_name='appointment')
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='appointments')
    
    requested_date = models.DateField('Proposed Visit Date')
    requested_time = models.CharField(
        'Preferred Time Slot',
        max_length=60,
        help_text='e.g., Morning (09:00 - 12:00) or Afternoon (14:00 - 17:00)'
    )
    confirmed_date_time = models.DateTimeField('Confirmed Date & Time', null=True, blank=True)
    status = models.CharField(
        'Appointment Status',
        max_length=20,
        choices=Status.choices,
        default=Status.REQUESTED
    )
    staff_notes = models.TextField('Staff Notes', blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Visit Appointment'
        verbose_name_plural = 'Visit Appointments'
        ordering = ['requested_date', '-created_at']

    def __str__(self):
        return f"Visit for {self.listing.title} on {self.requested_date} ({self.get_status_display()})"


class CustomerRating(models.Model):
    inquiry = models.OneToOneField(Inquiry, on_delete=models.CASCADE, related_name='customer_rating')
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='customer_ratings',
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    score = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    feedback = models.TextField(blank=True)
    issued_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-issued_at']

    @property
    def is_submitted(self):
        return self.submitted_at is not None
