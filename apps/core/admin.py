from django.contrib import admin
from .models import ActivityLog, SupportRequest


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor', 'action', 'details', 'ip_address')
    list_filter = ('action', 'created_at')
    search_fields = ('action', 'details', 'actor__email', 'ip_address')
    readonly_fields = ('created_at', 'actor', 'action', 'details', 'ip_address')

    def has_add_permission(self, request):
        return False


@admin.register(SupportRequest)
class SupportRequestAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'name', 'subject', 'status', 'assigned_to',
        'support_delivery_failed', 'created_at',
    )
    list_filter = ('status', 'support_delivery_failed', 'created_at')
    search_fields = ('reference', 'name', 'email', 'phone', 'subject', 'message')
    readonly_fields = ('reference', 'created_at', 'updated_at')
