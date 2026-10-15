from django import forms
from .models import Inquiry, InquiryMessage, Appointment
from apps.accounts.models import CustomUser


class PublicInquiryForm(forms.ModelForm):
    """
    Public form on listing detail page.
    Allows visitors to send inquiries and request a physical visit without creating an account.
    """
    request_visit = forms.BooleanField(
        label="I would like to request an in-person visit / test drive",
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_request_visit'})
    )
    visit_date = forms.DateField(
        label="Preferred Visit Date",
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_visit_date'})
    )
    visit_time_slot = forms.ChoiceField(
        label="Preferred Time Window",
        required=False,
        choices=[
            ('', '-- Select Time Window --'),
            ('Morning (08:30 - 11:30)', 'Morning (08:30 - 11:30)'),
            ('Afternoon (12:00 - 15:00)', 'Afternoon (12:00 - 15:00)'),
            ('Late Afternoon (15:00 - 18:00)', 'Late Afternoon (15:00 - 18:00)'),
            ('Weekend Saturday Morning', 'Weekend Saturday Morning'),
        ],
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_visit_time_slot'})
    )

    class Meta:
        model = Inquiry
        fields = ['customer_name', 'customer_phone', 'customer_email', 'preferred_channel', 'message']
        widgets = {
            'customer_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Marie Dupont'}),
            'customer_phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 670 00 00 00'}),
            'customer_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com (optional)'}),
            'preferred_channel': forms.Select(attrs={'class': 'form-select'}),
            'message': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Good afternoon. I am interested in this listing. Is it still available? I would like to arrange a visit...'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        request_visit = cleaned_data.get('request_visit')
        visit_date = cleaned_data.get('visit_date')
        visit_time_slot = cleaned_data.get('visit_time_slot')

        if request_visit:
            if not visit_date:
                self.add_error('visit_date', "Please specify your preferred visit date.")
            if not visit_time_slot:
                self.add_error('visit_time_slot', "Please choose a preferred time slot.")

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
        # Only active coordinators and staff can be assigned
        self.fields['assigned_to'].queryset = CustomUser.objects.filter(
            status=CustomUser.Status.ACTIVE,
            is_active=True
        ).order_by('full_name')
        self.fields['assigned_to'].empty_label = "-- Unassigned --"


class InquiryMessageForm(forms.ModelForm):
    """Form to add a response or internal staff note to an inquiry thread."""
    class Meta:
        model = InquiryMessage
        fields = ['message_text', 'is_internal_note']
        widgets = {
            'message_text': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Type your message or internal note here...'}),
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
            'staff_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Notes about the visit, meeting point, or outcome...'}),
        }
