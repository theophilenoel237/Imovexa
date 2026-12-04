from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.core.paginator import Paginator
from django.db.models import Q
from django.urls import reverse
from django.core.mail import send_mail
from django.conf import settings
from django.http import HttpResponseGone
from django.utils.translation import gettext as _

from .models import Inquiry, InquiryMessage, Appointment, CustomerRating
from .forms import InquiryAssignmentForm, InquiryMessageForm, AppointmentUpdateForm, CustomerRatingForm
from apps.accounts.models import CustomUser
from apps.accounts.permissions import hod_required, staff_or_hod_required
from apps.core.models import ActivityLog
from apps.core.notifications import deliver_notification_email


@hod_required
def hod_central_inbox_view(request):
    """
    Central HOD Inbox:
    Displays all incoming inquiries across all listings and coordinators.
    Filter by status (New/Unassigned, Assigned, In Progress, Resolved),
    assigned staff member, and search by customer name/reference code.
    """
    status_filter = request.GET.get('status', 'all')
    staff_id = request.GET.get('staff', '')
    unassigned_only = request.GET.get('unassigned', '')
    q = request.GET.get('q', '').strip()

    inquiries = Inquiry.objects.select_related('listing', 'assigned_to', 'assigned_by').prefetch_related('messages').order_by('-created_at')

    if unassigned_only == '1':
        inquiries = inquiries.filter(assigned_to__isnull=True)
    elif status_filter != 'all':
        inquiries = inquiries.filter(status=status_filter.upper())

    if staff_id:
        inquiries = inquiries.filter(assigned_to_id=staff_id)

    if q:
        inquiries = inquiries.filter(
            reference_number__icontains=q
        ) | inquiries.filter(
            customer_name__icontains=q
        ) | inquiries.filter(
            customer_phone__icontains=q
        ) | inquiries.filter(
            listing__reference_code__icontains=q
        )

    # Active staff and coordinators for assignment filter
    assignable_users = CustomUser.objects.filter(
        status=CustomUser.Status.ACTIVE,
        is_active=True,
    ).filter(
        Q(role=CustomUser.Role.STAFF)
        | Q(role=CustomUser.Role.COORDINATOR, is_approved=True)
    ).order_by('full_name')

    # Pagination
    paginator = Paginator(inquiries, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Inbox stats
    stats = {
        'total': Inquiry.objects.count(),
        'new_unassigned': Inquiry.objects.filter(assigned_to__isnull=True, status=Inquiry.Status.NEW).count(),
        'assigned': Inquiry.objects.filter(status=Inquiry.Status.ASSIGNED).count(),
        'in_progress': Inquiry.objects.filter(status=Inquiry.Status.IN_PROGRESS).count(),
        'resolved': Inquiry.objects.filter(status=Inquiry.Status.RESOLVED).count(),
        'pending_visits': Appointment.objects.filter(status=Appointment.Status.REQUESTED).count(),
    }

    return render(request, 'inquiries/hod_inbox.html', {
        'page_obj': page_obj,
        'stats': stats,
        'assignable_users': assignable_users,
        'selected_status': status_filter,
        'selected_staff': staff_id,
        'unassigned_only': unassigned_only,
        'selected_q': q,
    })


@staff_or_hod_required
def coordinator_inbox_view(request):
    """
    Inquiry workspace:
    Coordinators see assigned inquiries and inquiries for listings they own.
    Support staff see only assigned inquiries. HOD users retain full access.
    """
    if request.user.is_hod:
        inquiries = Inquiry.objects.all()
    elif request.user.is_support_staff:
        inquiries = Inquiry.objects.filter(assigned_to=request.user)
    else:
        inquiries = Inquiry.objects.filter(
            Q(assigned_to=request.user) | Q(listing__coordinator=request.user)
        )
    inquiries = inquiries.select_related(
        'listing', 'assigned_to'
    ).distinct().order_by('-created_at')

    status_filter = request.GET.get('status', 'all')
    if status_filter != 'all':
        inquiries = inquiries.filter(status=status_filter.upper())

    base_inquiries = inquiries
    stats = {
        'total': base_inquiries.count(),
        'pending_action': base_inquiries.filter(
            status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]
        ).count(),
        'resolved': base_inquiries.filter(status=Inquiry.Status.RESOLVED).count(),
    }

    return render(request, 'inquiries/coordinator_inbox.html', {
        'inquiries': inquiries,
        'stats': stats,
        'selected_status': status_filter,
    })


@staff_or_hod_required
def inquiry_thread_view(request, inquiry_id):
    """
    Detailed conversation and management view for an inquiry.
    Access is limited to the active HOD, the assigned user, or the listing's
    active coordinator; only the HOD can assign staff or issue ratings.
    Allows:
    - Reading customer message and conversation history.
    - Sending replies or internal staff notes.
    - Confirming/rescheduling physical visit appointments.
    - Assigning/reassigning staff (HOD only).
    """
    inquiry = get_object_or_404(
        Inquiry.objects.select_related('listing', 'assigned_to', 'assigned_by'),
        id=inquiry_id
    )

    # Permission check: only HOD, the assignee, or the listing coordinator can view.
    is_owner_coordinator = (
        inquiry.listing_id and inquiry.listing.coordinator == request.user
    )
    is_assigned_staff = (inquiry.assigned_to == request.user)
    if not (request.user.is_hod or is_assigned_staff or is_owner_coordinator):
        messages.error(request, "Permission denied: You are not assigned to this inquiry.")
        raise PermissionDenied("You do not have access to this inquiry.")

    # Try fetching appointment if exists
    appointment = getattr(inquiry, 'appointment', None)

    message_form = InquiryMessageForm()
    assign_form = InquiryAssignmentForm(instance=inquiry) if request.user.is_hod else None
    appointment_form = AppointmentUpdateForm(instance=appointment) if appointment else None

    if request.method == 'POST':
        # 1. Posting a new message or internal note
        if 'add_message' in request.POST:
            message_form = InquiryMessageForm(request.POST)
            if message_form.is_valid():
                msg = message_form.save(commit=False)
                msg.inquiry = inquiry
                msg.sender = request.user
                msg.save()

                # Automatically update inquiry status to IN_PROGRESS if newly handled
                if inquiry.status in [Inquiry.Status.NEW, Inquiry.Status.ASSIGNED]:
                    inquiry.status = Inquiry.Status.IN_PROGRESS
                    inquiry.save(update_fields=['status', 'updated_at'])

                if not msg.is_internal_note:
                    if inquiry.customer_email:
                        reply_body = _(
                            "Hello %(name)s,\n\n"
                            "There is a new response to your Imovexa inquiry %(reference)s "
                            "about %(listing)s:\n\n%(message)s\n\n"
                            "You can reply using your preferred contact channel or contact our support team."
                        ) % {
                            'name': inquiry.customer_name,
                            'reference': inquiry.reference_number,
                            'listing': inquiry.display_listing_title,
                            'message': msg.message_text,
                        }
                        if not deliver_notification_email(
                            subject=_("Update on your Imovexa inquiry %(reference)s") % {
                                'reference': inquiry.reference_number,
                            },
                            body=reply_body,
                            recipients=[inquiry.customer_email],
                            reply_to=settings.IMOVEXA_SUPPORT_EMAIL,
                        ):
                            messages.warning(
                                request,
                                _("The reply was saved to the inquiry, but the customer email could not be delivered."),
                            )
                    else:
                        messages.info(
                            request,
                            _("The reply was saved, but this customer has no email address. Contact them using their preferred channel."),
                        )

                ActivityLog.log(
                    actor=request.user,
                    action='INQUIRY_REPLIED',
                    details=f"Reply/Note added to inquiry {inquiry.reference_number} by {request.user.full_name}.",
                    request=request
                )
                messages.success(request, "Message / Note added to the conversation.")
                return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

        # 2. HOD Assigning or Reassigning
        elif 'assign_inquiry' in request.POST and request.user.is_hod:
            assign_form = InquiryAssignmentForm(request.POST, instance=inquiry)
            if assign_form.is_valid():
                updated_inquiry = assign_form.save(commit=False)
                updated_inquiry.assigned_by = request.user
                updated_inquiry.assigned_at = timezone.now()
                updated_inquiry.save()

                assigned_to_name = updated_inquiry.assigned_to.full_name if updated_inquiry.assigned_to else "Unassigned"
                ActivityLog.log(
                    actor=request.user,
                    action='INQUIRY_ASSIGNED',
                    details=f"Inquiry {inquiry.reference_number} assigned to {assigned_to_name}.",
                    request=request
                )
                messages.success(request, f"Inquiry assigned to {assigned_to_name}.")
                if updated_inquiry.assigned_to and updated_inquiry.customer_email:
                    delivered = deliver_notification_email(
                        subject=_("Your Imovexa inquiry %(reference)s has been assigned") % {
                            'reference': updated_inquiry.reference_number,
                        },
                        body=_(
                            "Hello %(name)s,\n\n"
                            "Your inquiry %(reference)s has been assigned to %(assignee)s for follow-up.\n"
                            "We will contact you through your preferred channel."
                        ) % {
                            'name': updated_inquiry.customer_name,
                            'reference': updated_inquiry.reference_number,
                            'assignee': assigned_to_name,
                        },
                        recipients=[updated_inquiry.customer_email],
                        reply_to=settings.IMOVEXA_SUPPORT_EMAIL,
                    )
                    if not delivered:
                        messages.warning(
                            request,
                            _("The inquiry was assigned, but the customer assignment notification could not be delivered."),
                        )
                return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

        # 3. Appointment update (Confirm, Reschedule, Complete, Cancel)
        elif 'update_appointment' in request.POST and appointment:
            previous_status = appointment.status
            previous_confirmed_time = appointment.confirmed_date_time
            appointment_form = AppointmentUpdateForm(request.POST, instance=appointment)
            if appointment_form.is_valid():
                apt = appointment_form.save()
                inquiry.save(update_fields=['updated_at'])
                ActivityLog.log(
                    actor=request.user,
                    action='APPOINTMENT_UPDATED',
                    details=f"Visit appointment for {inquiry.reference_number} marked as {apt.get_status_display()}.",
                    request=request
                )
                messages.success(request, f"Visit appointment updated to: {apt.get_status_display()}.")
                notify_customer = (
                    apt.status in [
                        Appointment.Status.CONFIRMED,
                        Appointment.Status.RESCHEDULED,
                        Appointment.Status.CANCELLED,
                    ]
                    and (
                        apt.status != previous_status
                        or apt.confirmed_date_time != previous_confirmed_time
                    )
                )
                if notify_customer:
                    if inquiry.customer_email:
                        appointment_details = _(
                            "Appointment status: %(status)s\n"
                            "Requested date: %(date)s\nPreferred time: %(time)s"
                        ) % {
                            'status': apt.get_status_display(),
                            'date': apt.requested_date,
                            'time': apt.requested_time,
                        }
                        if apt.confirmed_date_time:
                            appointment_details += _(
                                "\nConfirmed date and time: %(datetime)s"
                            ) % {
                                'datetime': timezone.localtime(
                                    apt.confirmed_date_time
                                ).strftime('%Y-%m-%d %H:%M'),
                            }
                        appointment_body = _(
                            "Hello %(name)s,\n\n"
                            "There is an update to your Imovexa visit request for %(listing)s "
                            "(inquiry %(reference)s).\n\n%(details)s\n\n"
                            "Please contact our team if you have any questions."
                        ) % {
                            'name': inquiry.customer_name,
                            'listing': inquiry.display_listing_title,
                            'reference': inquiry.reference_number,
                            'details': appointment_details,
                        }
                        if not deliver_notification_email(
                            subject=_("Update to your Imovexa visit request %(reference)s") % {
                                'reference': inquiry.reference_number,
                            },
                            body=appointment_body,
                            recipients=[inquiry.customer_email],
                            reply_to=settings.IMOVEXA_SUPPORT_EMAIL,
                        ):
                            messages.warning(
                                request,
                                _("The appointment was updated, but the customer email could not be delivered."),
                            )
                    else:
                        messages.warning(
                            request,
                            _("The appointment was updated, but this customer has no email address. Contact them using their preferred channel."),
                        )
                return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

        elif 'issue_rating' in request.POST and request.user.is_hod:
            service_complete = (
                inquiry.status in [Inquiry.Status.RESOLVED, Inquiry.Status.CLOSED]
                or (
                    inquiry.listing_id
                    and inquiry.listing.status in [inquiry.listing.Status.SOLD, inquiry.listing.Status.RENTED]
                )
                or (appointment and appointment.status == Appointment.Status.COMPLETED)
            )
            if not service_complete:
                messages.error(request, "A satisfaction survey can only be sent after the inquiry or appointment is completed.")
            else:
                agent = (
                    inquiry.assigned_to
                    if inquiry.assigned_to and not inquiry.assigned_to.is_hod
                    else inquiry.listing.coordinator if inquiry.listing_id else None
                )
                rating = CustomerRating.objects.get_or_create(
                    inquiry=inquiry,
                    defaults={'agent': agent},
                )[0]
                if not rating.is_submitted:
                    rating.agent = agent
                    rating.save(update_fields=['agent'])
                    rating_url = request.build_absolute_uri(
                        reverse('inquiries:customer_rating', kwargs={'token': rating.token})
                    )
                    ActivityLog.log(
                        actor=request.user,
                        action='CUSTOMER_FOLLOWUP_SENT',
                        details=f"Administrator issued satisfaction follow-up for inquiry {inquiry.reference_number}.",
                        request=request,
                    )
                    if inquiry.customer_email:
                        try:
                            send_mail(
                                subject=f"How was your Imovexa service? ({inquiry.reference_number})",
                                message=f"Please rate the agent who assisted you: {rating_url}",
                                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
                                recipient_list=[inquiry.customer_email],
                                fail_silently=False,
                            )
                            messages.success(request, f"Follow-up survey sent to {inquiry.customer_email}. Link: {rating_url}")
                        except Exception:
                            messages.warning(request, f"Could not deliver email automatically. Share this follow-up link directly: {rating_url}")
                    else:
                        messages.info(request, f"Share this one-time follow-up link with the customer: {rating_url}")
                else:
                    messages.warning(request, "This customer has already submitted a rating.")
            return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

        # 4. Quick status change (e.g. mark RESOLVED or CLOSED)
        elif 'change_status' in request.POST:
            new_status = request.POST.get('status')
            if new_status in dict(Inquiry.Status.choices):
                inquiry.status = new_status
                inquiry.save(update_fields=['status', 'updated_at'])
                messages.success(request, f"Inquiry status set to {inquiry.get_status_display()}.")
                return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

    # Fetch messages thread
    thread_messages = inquiry.messages.select_related('sender').all()
    customer_rating = getattr(inquiry, 'customer_rating', None)
    rating_url = (
        request.build_absolute_uri(reverse('inquiries:customer_rating', kwargs={'token': customer_rating.token}))
        if customer_rating and not customer_rating.is_submitted else None
    )

    return render(request, 'inquiries/inquiry_thread.html', {
        'inquiry': inquiry,
        'appointment': appointment,
        'thread_messages': thread_messages,
        'message_form': message_form,
        'assign_form': assign_form,
        'appointment_form': appointment_form,
        'customer_rating': customer_rating,
        'rating_url': rating_url,
        'service_complete': (
            inquiry.status in [Inquiry.Status.RESOLVED, Inquiry.Status.CLOSED]
            or (
                inquiry.listing_id
                and inquiry.listing.status in [inquiry.listing.Status.SOLD, inquiry.listing.Status.RENTED]
            )
            or (appointment and appointment.status == Appointment.Status.COMPLETED)
        ),
    })


def customer_rating_view(request, token):
    rating = get_object_or_404(
        CustomerRating.objects.select_related('agent', 'inquiry'),
        token=token,
    )
    if rating.is_submitted:
        return HttpResponseGone(_("This rating link has already been used."))
    form = CustomerRatingForm(request.POST or None, instance=rating)
    if request.method == 'POST' and form.is_valid():
        rating = form.save(commit=False)
        rating.submitted_at = timezone.now()
        rating.save(update_fields=['score', 'feedback', 'submitted_at'])
        return render(request, 'inquiries/customer_rating_submitted.html', {'rating': rating})
    return render(request, 'inquiries/customer_rating.html', {'form': form, 'rating': rating})
