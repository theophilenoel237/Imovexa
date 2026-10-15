from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import PasswordChangeForm
from .models import CustomUser


class CoordinatorRegistrationForm(forms.ModelForm):
    """
    Registration form for prospective listing coordinators.
    Role is strictly hardcoded to COORDINATOR and status to PENDING_APPROVAL.
    """
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter a secure password (min 8 chars)'}),
        min_length=8
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Repeat your password'})
    )

    class Meta:
        model = CustomUser
        fields = ['full_name', 'email', 'phone_number', 'whatsapp_number', 'agency_name', 'bio']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. John Doe'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'name@example.com'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 6XX XX XX XX'}),
            'whatsapp_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. +237 6XX XX XX XX'}),
            'agency_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Agency / Branch name (optional)'}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Brief description of your real estate or automotive experience (optional)'}),
        }

    def clean_email(self):
        email = self.cleaned_data.get('email', '').lower()
        if CustomUser.objects.filter(email=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', "Passwords do not match.")

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        # Security: Force role and pending status
        user.role = CustomUser.Role.COORDINATOR
        user.status = CustomUser.Status.PENDING_APPROVAL
        user.is_approved = False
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
        label="Email Address",
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter your registered email', 'autocomplete': 'email'})
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter your password', 'autocomplete': 'current-password'})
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
                        raise forms.ValidationError("Invalid email or password.")
                except CustomUser.DoesNotExist:
                    raise forms.ValidationError("Invalid email or password.")

            if user is not None:
                if not user.is_active:
                    raise forms.ValidationError("This account is inactive. Please contact the administrator.")
                
                # Check coordinator approval status
                if user.is_coordinator:
                    if user.status == CustomUser.Status.PENDING_APPROVAL or not user.is_approved:
                        raise forms.ValidationError(
                            "Your coordinator account is currently pending approval by the Head of Department (HOD). "
                            "You will be granted access once approved."
                        )
                    elif user.status == CustomUser.Status.SUSPENDED:
                        raise forms.ValidationError("Your coordinator account has been suspended. Please contact the Head of Department.")
                    elif user.status == CustomUser.Status.REJECTED:
                        raise forms.ValidationError("Your coordinator application was rejected. Please contact support.")

            self.user = user

        return self.cleaned_data

    def get_user(self):
        return getattr(self, 'user', None)


class UserProfileForm(forms.ModelForm):
    """Form for users to update their profile info."""
    class Meta:
        model = CustomUser
        fields = ['full_name', 'phone_number', 'whatsapp_number', 'agency_name', 'bio', 'avatar']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control'}),
            'whatsapp_number': forms.TextInput(attrs={'class': 'form-control'}),
            'agency_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'avatar': forms.FileInput(attrs={'class': 'form-control'}),
        }


class CoordinatorApprovalActionForm(forms.Form):
    """HOD action form for coordinators (Approve / Reject / Suspend / Reactivate)."""
    ACTION_CHOICES = [
        ('approve', 'Approve Account'),
        ('reject', 'Reject Application'),
        ('suspend', 'Suspend Account'),
        ('reactivate', 'Reactivate Account'),
    ]
    action = forms.ChoiceField(choices=ACTION_CHOICES, widget=forms.Select(attrs={'class': 'form-select'}))
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Reason or note (optional for approval, recommended for rejection/suspension)'})
    )
