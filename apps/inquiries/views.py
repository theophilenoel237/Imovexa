from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.core.paginator import Paginator

from .models import Inquiry, InquiryMessage, Appointment
from .forms import InquiryAssignmentForm, InquiryMessageForm, AppointmentUpdateForm
from apps.accounts.models import CustomUser
from apps.accounts.permissions import hod_required, staff_or_hod_required
from apps.core.models import ActivityLog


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
        role__in=[CustomUser.Role.STAFF, CustomUser.Role.COORDINATOR],
        status=CustomUser.Status.ACTIVE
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
    Assigned Inquiries Workspace:
    Shows inquiries assigned to the current logged-in coordinator or support staff.
    """
    inquiries = Inquiry.objects.filter(
        assigned_to=request.user
    ).select_related('listing', 'assigned_to').order_by('-created_at')

    status_filter = request.GET.get('status', 'all')
    if status_filter != 'all':
        inquiries = inquiries.filter(status=status_filter.upper())

    stats = {
        'total': Inquiry.objects.filter(assigned_to=request.user).count(),
        'pending_action': Inquiry.objects.filter(
            assigned_to=request.user,
            status__in=[Inquiry.Status.NEW, Inquiry.Status.ASSIGNED, Inquiry.Status.IN_PROGRESS]
        ).count(),
        'resolved': Inquiry.objects.filter(assigned_to=request.user, status=Inquiry.Status.RESOLVED).count(),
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

    # Permission check: Only HOD, or assigned staff, or the listing coordinator can view
    is_owner_coordinator = (inquiry.listing.coordinator == request.user)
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
                return redirect('inquiries:inquiry_thread', inquiry_id=inquiry.id)

        # 3. Appointment update (Confirm, Reschedule, Complete, Cancel)
        elif 'update_appointment' in request.POST and appointment:
            appointment_form = AppointmentUpdateForm(request.POST, instance=appointment)
            if appointment_form.is_valid():
                apt = appointment_form.save()
                ActivityLog.log(
                    actor=request.user,
                    action='APPOINTMENT_UPDATED',
                    details=f"Visit appointment for {inquiry.reference_number} marked as {apt.get_status_display()}.",
                    request=request
                )
                messages.success(request, f"Visit appointment updated to: {apt.get_status_display()}.")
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

    return render(request, 'inquiries/inquiry_thread.html', {
        'inquiry': inquiry,
        'appointment': appointment,
        'thread_messages': thread_messages,
        'message_form': message_form,
        'assign_form': assign_form,
        'appointment_form': appointment_form,
    })
