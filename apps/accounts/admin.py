from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    CustomUser,
    PlanSubscription,
    RegistrationFingerprint,
    CoordinatorConversation,
    CoordinatorMessage,
)


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ('email', 'full_name', 'role', 'status', 'is_approved', 'phone_number', 'is_staff', 'created_at')
    list_filter = ('role', 'status', 'is_approved', 'is_staff', 'is_superuser')
    search_fields = ('email', 'full_name', 'phone_number', 'agency_name')
    ordering = ('-created_at',)

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal Info', {'fields': ('full_name', 'phone_number', 'whatsapp_number', 'agency_name', 'bio', 'avatar')}),
        ('Role & Governance', {'fields': ('role', 'status', 'is_approved', 'approved_by', 'approved_at', 'trial_started_at', 'registration_ip_hash', 'rejection_reason')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important Dates', {'fields': ('last_login', 'created_at', 'updated_at')}),
    )
    readonly_fields = ('created_at', 'updated_at', 'approved_at')

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'full_name', 'password1', 'password2', 'role', 'status'),
        }),
    )


@admin.register(PlanSubscription)
class PlanSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('coordinator', 'plan', 'amount', 'payment_method', 'payment_reference', 'status', 'starts_at', 'ends_at')
    list_filter = ('plan', 'status', 'payment_method')
    search_fields = ('coordinator__email', 'coordinator__full_name', 'payment_reference')


@admin.register(RegistrationFingerprint)
class RegistrationFingerprintAdmin(admin.ModelAdmin):
    list_display = ('ip_hash', 'user', 'registered_at')
    search_fields = ('ip_hash', 'user__email', 'user__full_name')
    readonly_fields = ('ip_hash', 'user', 'registered_at')


@admin.register(CoordinatorConversation)
class CoordinatorConversationAdmin(admin.ModelAdmin):
    list_display = ('coordinator', 'updated_at')
    search_fields = ('coordinator__email', 'coordinator__full_name')


@admin.register(CoordinatorMessage)
class CoordinatorMessageAdmin(admin.ModelAdmin):
    list_display = ('conversation', 'sender', 'created_at')
    search_fields = ('conversation__coordinator__email', 'sender__email', 'message_text')
