from django.contrib import admin
from .models import Inquiry, InquiryMessage, Appointment, CustomerRating


class InquiryMessageInline(admin.TabularInline):
    model = InquiryMessage
    extra = 0
    readonly_fields = ('created_at',)


class AppointmentInline(admin.StackedInline):
    model = Appointment
    extra = 0


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
    list_display = (
        'reference_number', 'customer_name', 'customer_phone',
        'listing_reference', 'listing_title', 'assigned_to', 'status', 'created_at',
    )
    list_filter = ('status', 'preferred_channel', 'assigned_to')
    search_fields = (
        'reference_number', 'customer_name', 'customer_phone', 'customer_email',
        'listing_reference', 'listing_title', 'listing__reference_code',
    )
    readonly_fields = ('reference_number', 'created_at', 'updated_at')
    inlines = [InquiryMessageInline, AppointmentInline]


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        'inquiry', 'listing_reference', 'listing_title', 'requested_date',
        'requested_time', 'confirmed_date_time', 'status',
    )
    list_filter = ('status', 'requested_date')
    search_fields = (
        'inquiry__reference_number', 'inquiry__customer_name',
        'listing_reference', 'listing_title', 'listing__title',
    )


@admin.register(InquiryMessage)
class InquiryMessageAdmin(admin.ModelAdmin):
    list_display = ('inquiry', 'sender', 'is_internal_note', 'created_at')
    list_filter = ('is_internal_note',)


@admin.register(CustomerRating)
class CustomerRatingAdmin(admin.ModelAdmin):
    list_display = ('inquiry', 'agent', 'score', 'issued_at', 'submitted_at')
    list_filter = ('score', 'submitted_at')
    search_fields = ('inquiry__reference_number', 'inquiry__customer_name', 'agent__full_name')
    readonly_fields = ('token', 'issued_at')
