from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import PasswordChangeForm
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from .models import CustomUser, PlanSubscription, CoordinatorMessage


class CoordinatorRegistrationForm(forms.ModelForm):
    """
    Registration form for prospective listing coordinators.
    Role is strictly hardcoded to COORDINATOR and activated immediately.
    """
    password = forms.CharField(
        label=_("Password"),
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': _('Enter a secure password (min 8 chars)')}),
        min_length=8
    )
    confirm_password = forms.CharField(
        label=_("Confirm Password"),
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': _('Repeat your password')})
    )

    class Meta:
        model = CustomUser
        fields = ['full_name', 'email', 'phone_number', 'whatsapp_number', 'agency_name', 'bio', 'avatar']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('e.g. John Doe')}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 6XX XX XX XX'}),
            'whatsapp_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 6XX XX XX XX'}),
            'agency_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('Agency / Branch name (optional)')}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': _('Brief description of your real estate or automotive experience (optional)')}),
            'avatar': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email', '').lower()
        if CustomUser.objects.filter(email=email).exists():
            raise forms.ValidationError(_("An account with this email address already exists."))
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', _("Passwords do not match."))

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        # Security: Force role to COORDINATOR and auto-activate without HOD approval
        now = timezone.now()
        user.role = CustomUser.Role.COORDINATOR
        user.status = CustomUser.Status.ACTIVE
        user.is_approved = True
        user.approved_at = now
        user.trial_started_at = now
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class LoginForm(forms.Form):
    """
    Login form verifying credentials and checking account approval status.
    """
    email = forms.EmailField(
        label=_("Email Address"),
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': _('Enter your registered email'), 'autocomplete': 'email'})
    )
    password = forms.CharField(
        label=_("Password"),
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': _('Enter your password'), 'autocomplete': 'current-password'})
    )

    def clean(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        password = self.cleaned_data.get('password')

        if email and password:
            user = authenticate(username=email, password=password)
            if not user:
                # Check if user exists to provide helpful context or standard error
                try:
                    existing_user = CustomUser.objects.get(email=email)
                    if not existing_user.check_password(password):
                        raise forms.ValidationError(_("Invalid email or password."))
                except CustomUser.DoesNotExist:
                    raise forms.ValidationError(_("Invalid email or password."))

            if user is not None:
                if not user.is_active:
                    raise forms.ValidationError(_("This account is inactive. Please contact the administrator."))
                
                # Check coordinator approval status
                if user.is_coordinator:
                    if user.status == CustomUser.Status.PENDING_APPROVAL or not user.is_approved:
                        raise forms.ValidationError(
                            _("Your coordinator account is currently pending approval by the Head of Department (HOD). "
                              "You will be granted access once approved.")
                        )
                    elif user.status == CustomUser.Status.SUSPENDED:
                        raise forms.ValidationError(_("Your coordinator account has been suspended. Please contact the Head of Department."))
                    elif user.status == CustomUser.Status.REJECTED:
                        raise forms.ValidationError(_("Your coordinator application was rejected. Please contact support."))

            self.user = user

        return self.cleaned_data

    def get_user(self):
        return getattr(self, 'user', None)


class UserProfileForm(forms.ModelForm):
    """Form for users to update their profile info including account name (email)."""
    class Meta:
        model = CustomUser
        fields = ['email', 'full_name', 'phone_number', 'whatsapp_number', 'agency_name', 'bio', 'avatar']
        widgets = {
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}),
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'whatsapp_number': forms.TextInput(attrs={'class': 'form-control'}),
            'agency_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'avatar': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if not email:
            raise forms.ValidationError(_("Email address is required."))
        if CustomUser.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("An account with this email address already exists."))
        return email


class CoordinatorApprovalActionForm(forms.Form):
    """HOD action form for coordinators (Approve / Reject / Suspend / Reactivate)."""
    ACTION_LABELS = {
        'approve': _('Approve Account'),
        'reject': _('Reject Application'),
        'suspend': _('Suspend Account'),
        'reactivate': _('Reactivate Account'),
    }
    action = forms.ChoiceField(
        choices=list(ACTION_LABELS.items()),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': _('Reason or note (optional for approval, recommended for rejection/suspension)')})
    )

    def __init__(self, *args, target=None, **kwargs):
        super().__init__(*args, **kwargs)
        if target is None:
            choices = list(self.ACTION_LABELS.items())
        elif target.is_hod:
            choices = []
        elif target.is_coordinator:
            choices = []
            if not target.is_approved or target.status in (
                CustomUser.Status.PENDING_APPROVAL,
                CustomUser.Status.REJECTED,
            ):
                choices.append(('approve', self.ACTION_LABELS['approve']))
                if target.status == CustomUser.Status.PENDING_APPROVAL:
                    choices.append(('reject', self.ACTION_LABELS['reject']))
            elif target.status == CustomUser.Status.ACTIVE:
                choices.append(('suspend', self.ACTION_LABELS['suspend']))
            elif target.status == CustomUser.Status.SUSPENDED:
                choices.append(('reactivate', self.ACTION_LABELS['reactivate']))
        elif target.is_support_staff:
            choices = []
            if target.is_active and target.status == CustomUser.Status.ACTIVE:
                choices.append(('suspend', self.ACTION_LABELS['suspend']))
            elif target.is_active and target.status == CustomUser.Status.SUSPENDED:
                choices.append(('reactivate', self.ACTION_LABELS['reactivate']))
        else:
            choices = []
        self.fields['action'].choices = choices


class SubscriptionRequestForm(forms.ModelForm):
    class Meta:
        model = PlanSubscription
        fields = ['plan', 'payment_method', 'payment_reference']
        widgets = {
            'plan': forms.Select(attrs={'class': 'form-select'}),
            'payment_method': forms.Select(attrs={'class': 'form-select'}),
            'payment_reference': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def clean_payment_reference(self):
        value = self.cleaned_data['payment_reference'].strip()
        if not value:
            raise forms.ValidationError(_("Enter the payment transaction reference."))
        return value


class CoordinatorMessageForm(forms.ModelForm):
    class Meta:
        model = CoordinatorMessage
        fields = ['message_text']
        widgets = {
            'message_text': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': _('Write a message to the administrator or coordinator...'),
            }),
        }
