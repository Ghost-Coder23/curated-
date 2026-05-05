from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django import forms

from .models import ContactMessage, MOBILE_PAYMENT_METHOD_CHOICES, SavedAddress, SupportReply


SUPPORT_SUBJECT_CHOICES = [
    ('Order Issue', 'Order Issue'),
    ('Returns & Refunds', 'Returns & Refunds'),
    ('Product Question', 'Product Question'),
    ('Other', 'Other'),
]

class ContactMessageForm(forms.ModelForm):
    subject = forms.ChoiceField(
        choices=SUPPORT_SUBJECT_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'your@email.com'}),
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Tell us how we can help...'}),
        }


class CheckoutForm(forms.Form):
    email = forms.EmailField(
        error_messages={'required': 'Please enter your email address.'},
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'john@example.com',
            'autocomplete': 'email',
        })
    )
    phone_number = forms.CharField(
        max_length=20,
        error_messages={'required': 'Please enter your mobile number.'},
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0771234567',
            'autocomplete': 'tel',
            'inputmode': 'tel',
        })
    )
    payment_method = forms.ChoiceField(
        choices=MOBILE_PAYMENT_METHOD_CHOICES,
        error_messages={'required': 'Please select a payment method.'},
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    def clean_phone_number(self):
        raw_phone = (self.cleaned_data['phone_number'] or '').strip()
        digits = ''.join(ch for ch in raw_phone if ch.isdigit())

        if digits.startswith('0'):
            digits = '263' + digits[1:]
        elif not digits.startswith('263'):
            raise forms.ValidationError(
                'Enter a valid Zimbabwe mobile number, like 0771234567 or 263771234567.'
            )

        if len(digits) != 12:
            raise forms.ValidationError(
                'Enter a valid Zimbabwe mobile number, like 0771234567 or 263771234567.'
            )

        return digits


class SupportStartForm(forms.Form):
    subject = forms.ChoiceField(
        choices=SUPPORT_SUBJECT_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    message = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Tell us how we can help...'}),
    )


class SavedAddressForm(forms.ModelForm):
    class Meta:
        model = SavedAddress
        fields = [
            'label',
            'full_name',
            'phone',
            'address_line1',
            'address_line2',
            'city',
            'zip_code',
            'country',
            'is_default',
        ]
        widgets = {
            'label': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Home, Work, etc.'}),
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Jane Doe'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+1 555 000 0000'}),
            'address_line1': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '123 Main Street'}),
            'address_line2': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Apartment, suite, etc. (optional)'}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Harare'}),
            'zip_code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '00000'}),
            'country': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Zimbabwe'}),
            'is_default': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class SupportReplyForm(forms.ModelForm):
    class Meta:
        model = SupportReply
        fields = ['message']
        widgets = {
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Write your reply...'}),
        }


class SupportLookupForm(forms.Form):
    reference_code = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'SUP1234567'}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'your@email.com'}),
    )


class CuratedPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        })


class CuratedSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        password_attrs = {
            'class': 'form-control',
            'autocomplete': 'new-password',
        }
        self.fields['new_password1'].widget.attrs.update(password_attrs)
        self.fields['new_password2'].widget.attrs.update(password_attrs)
