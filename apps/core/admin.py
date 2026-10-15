from django.contrib import admin
from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor', 'action', 'details', 'ip_address')
    list_filter = ('action', 'created_at')
    search_fields = ('action', 'details', 'actor__email', 'ip_address')
    readonly_fields = ('created_at', 'actor', 'action', 'details', 'ip_address')

    def has_add_permission(self, request):
        return False
