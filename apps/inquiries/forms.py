from django import forms
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from .models import Inquiry, InquiryMessage, Appointment, CustomerRating
from apps.accounts.models import CustomUser


class PublicInquiryForm(forms.ModelForm):
    """
    Public form on listing detail page.
    Allows visitors to send inquiries and request a physical visit without creating an account.
    """
    request_visit = forms.BooleanField(
        label=_("I would like to request an in-person visit / test drive"),
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_request_visit'})
    )
    visit_date = forms.DateField(
        label=_("Preferred Visit Date"),
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_visit_date'})
    )
    visit_time_slot = forms.ChoiceField(
        label=_("Preferred Time Window"),
        required=False,
        choices=[
            ('', _('-- Select Time Window --')),
            ('Morning (08:30 - 11:30)', _('Morning (08:30 - 11:30)')),
            ('Afternoon (12:00 - 15:00)', _('Afternoon (12:00 - 15:00)')),
            ('Late Afternoon (15:00 - 18:00)', _('Late Afternoon (15:00 - 18:00)')),
            ('Weekend Saturday Morning', _('Weekend Saturday Morning')),
        ],
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_visit_time_slot'})
    )
    website = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'visually-hidden',
            'tabindex': '-1',
            'autocomplete': 'off',
            'aria-hidden': 'true',
        }),
    )

    class Meta:
        model = Inquiry
        fields = ['customer_name', 'customer_phone', 'customer_email', 'preferred_channel', 'message']
        widgets = {
            'customer_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. Marie Dupont')}),
            'customer_phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 670 00 00 00'}),
            'customer_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': _('name@example.com (optional)')}),
            'preferred_channel': forms.Select(attrs={'class': 'form-select'}),
            'message': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': _('Good afternoon. I am interested in this listing. Is it still available? I would like to arrange a visit...')
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('website'):
            raise forms.ValidationError(_("This inquiry could not be accepted."))

        request_visit = cleaned_data.get('request_visit')
        visit_date = cleaned_data.get('visit_date')
        visit_time_slot = cleaned_data.get('visit_time_slot')

        if request_visit:
            if not visit_date:
                self.add_error('visit_date', _("Please specify your preferred visit date."))
            elif visit_date < timezone.localdate():
                self.add_error('visit_date', _("The requested visit date cannot be in the past."))
            if not visit_time_slot:
                self.add_error('visit_time_slot', _("Please choose a preferred time slot."))

        return cleaned_data


class InquiryAssignmentForm(forms.ModelForm):
    """Form used by HOD to assign an inquiry to a coordinator or support staff."""
    class Meta:
        model = Inquiry
        fields = ['assigned_to', 'status']
        widgets = {
            'assigned_to': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only active support staff and approved coordinators can be assigned.
        self.fields['assigned_to'].queryset = CustomUser.objects.filter(
            status=CustomUser.Status.ACTIVE,
            is_active=True,
        ).filter(
            Q(role=CustomUser.Role.STAFF)
            | Q(role=CustomUser.Role.COORDINATOR, is_approved=True)
        ).order_by('full_name')
        self.fields['assigned_to'].empty_label = _("-- Unassigned --")


class InquiryMessageForm(forms.ModelForm):
    """Form to add a response or internal staff note to an inquiry thread."""
    class Meta:
        model = InquiryMessage
        fields = ['message_text', 'is_internal_note']
        widgets = {
            'message_text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': _('Type your message or internal note here...')}),
            'is_internal_note': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class AppointmentUpdateForm(forms.ModelForm):
    """Form to update appointment status, confirmed time, and staff notes."""
    class Meta:
        model = Appointment
        fields = ['status', 'confirmed_date_time', 'staff_notes']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select'}),
            'confirmed_date_time': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'staff_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': _('Notes about the visit, meeting point, or outcome...')}),
        }


class CustomerRatingForm(forms.ModelForm):
    score = forms.TypedChoiceField(
        choices=[('', _('-- Select rating --'))] + [(n, str(n)) for n in range(1, 6)],
        required=True,
        coerce=int,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = CustomerRating
        fields = ['score', 'feedback']
        widgets = {
            'feedback': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': _('Tell us about the service you received (optional).'),
            }),
        }
