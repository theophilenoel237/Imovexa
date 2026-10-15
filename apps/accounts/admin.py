from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ('email', 'full_name', 'role', 'status', 'is_approved', 'phone_number', 'is_staff', 'created_at')
    list_filter = ('role', 'status', 'is_approved', 'is_staff', 'is_superuser')
    search_fields = ('email', 'full_name', 'phone_number', 'agency_name')
    ordering = ('-created_at',)

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal Info', {'fields': ('full_name', 'phone_number', 'whatsapp_number', 'agency_name', 'bio', 'avatar')}),
        ('Role & Governance', {'fields': ('role', 'status', 'is_approved', 'approved_by', 'approved_at', 'rejection_reason')}),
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
