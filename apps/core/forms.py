from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


class ContactForm(forms.Form):
    name = forms.CharField(
        max_length=150,
        label=_("Your Name"),
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    email = forms.EmailField(
        required=False,
        label=_("Email Address"),
        widget=forms.EmailInput(attrs={'class': 'form-control'}),
    )
    phone = forms.CharField(
        required=False,
        max_length=30,
        label=_("Phone Number"),
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    subject = forms.CharField(
        max_length=150,
        label=_("Subject"),
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    message = forms.CharField(
        max_length=5000,
        label=_("Message"),
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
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

    def clean_subject(self):
        subject = self.cleaned_data['subject']
        if '\r' in subject or '\n' in subject:
            raise ValidationError(_("Enter a subject on one line."))
        return subject

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('website'):
            raise ValidationError(_("This message could not be accepted."))
        if not cleaned_data.get('email') and not cleaned_data.get('phone'):
            self.add_error('phone', _("Provide an email address or phone number so we can reply."))
        return cleaned_data
