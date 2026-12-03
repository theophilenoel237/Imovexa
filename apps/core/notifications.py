import logging
import smtplib

from django.conf import settings
from django.core.mail import EmailMessage


logger = logging.getLogger(__name__)


def deliver_notification_email(subject, body, recipients, reply_to=None):
    try:
        email = EmailMessage(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=recipients,
            reply_to=[reply_to] if reply_to else None,
        )
        sent_count = email.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception("Could not deliver Imovexa email notification (subject=%s).", subject)
        return False

    if sent_count != 1:
        logger.error("Imovexa email notification was not delivered (subject=%s).", subject)
        return False
    return True
