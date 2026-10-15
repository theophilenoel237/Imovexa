from django.db import models
from django.utils import timezone
from django.conf import settings


class ActivityLog(models.Model):
    """
    Central audit log for critical system events:
    - User logins & registrations
    - Coordinator approvals / suspensions
    - Listing creations, edits, status transitions, deletions
    - Inquiry assignments and appointment status updates
    """
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs'
    )
    action = models.CharField(max_length=60, db_index=True)
    details = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Activity Log'
        verbose_name_plural = 'Activity Logs'

    def __str__(self):
        actor_name = self.actor.full_name if self.actor else 'System'
        return f"[{self.created_at.strftime('%Y-%m-%d %H:%M')}] {actor_name}: {self.action}"

    @classmethod
    def log(cls, actor, action, details='', request=None):
        """Helper method to record audit log entries safely."""
        ip = None
        if request:
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip = x_forwarded_for.split(',')[0].strip()
            else:
                ip = request.META.get('REMOTE_ADDR')

        return cls.objects.create(
            actor=actor if actor and actor.is_authenticated else None,
            action=action,
            details=details,
            ip_address=ip
        )
