import re
from django import forms
from django.core.exceptions import ValidationError
from .models import UserProfile, Review, Order

class UserProfileForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=150,
        required=True,
        error_messages={
            'required': 'First name is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'First Name', 'id': 'id_first_name'})
    )
    last_name = forms.CharField(
        max_length=150,
        required=True,
        error_messages={
            'required': 'Last name is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Last Name', 'id': 'id_last_name'})
    )
    phone = forms.CharField(
        max_length=25,
        required=True,
        error_messages={
            'required': 'Phone number is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': '10-digit Phone Number', 'id': 'id_phone'})
    )
    address = forms.CharField(
        required=True,
        error_messages={
            'required': 'Street address is required.',
        },
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Street Address / Apartment / Suite', 'id': 'id_address'})
    )
    city = forms.CharField(
        max_length=100,
        required=True,
        error_messages={
            'required': 'City is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'City', 'id': 'id_city'})
    )
    state = forms.CharField(
        max_length=100,
        required=True,
        error_messages={
            'required': 'State / Province is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'State / Province', 'id': 'id_state'})
    )
    pincode = forms.CharField(
        max_length=10,
        required=True,
        error_messages={
            'required': 'PIN / Postal code is required.',
        },
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': '6-digit PIN Code', 'id': 'id_pincode'})
    )

    class Meta:
        model = UserProfile
        fields = ['phone', 'address', 'city', 'state', 'pincode']

    def clean_first_name(self):
        val = self.cleaned_data.get('first_name', '').strip()
        if len(val) < 2:
            raise ValidationError('First name must be at least 2 characters long.')
        if not re.match(r"^[A-Za-z\s.'-]+$", val):
            raise ValidationError('First name can only contain letters and standard name characters.')
        return val

    def clean_last_name(self):
        val = self.cleaned_data.get('last_name', '').strip()
        if len(val) < 1:
            raise ValidationError('Last name is required.')
        if not re.match(r"^[A-Za-z\s.'-]+$", val):
            raise ValidationError('Last name can only contain letters and standard name characters.')
        return val

    def clean_phone(self):
        val = self.cleaned_data.get('phone', '').strip()
        # Remove common separators
        cleaned = re.sub(r'[\s\-\(\)]', '', val)
        has_plus_91 = cleaned.startswith('+91') or val.startswith('+91')
        if cleaned.startswith('+91'):
            cleaned = cleaned[3:]
        elif cleaned.startswith('0') and len(cleaned) == 11:
            cleaned = cleaned[1:]

        if not re.match(r'^[6-9]\d{9}$', cleaned):
            raise ValidationError('Please enter a valid 10-digit Indian mobile number (e.g., 9876543210).')
        if has_plus_91:
            return f"+91 {cleaned}"
        return cleaned

    def clean_address(self):
        val = self.cleaned_data.get('address', '').strip()
        if len(val) < 5:
            raise ValidationError('Please provide a complete street address (minimum 5 characters).')
        return val

    def clean_city(self):
        val = self.cleaned_data.get('city', '').strip()
        if len(val) < 2:
            raise ValidationError('Please enter a valid city name.')
        if not re.match(r"^[A-Za-z\s.'-]+$", val):
            raise ValidationError('City name can only contain letters and spaces.')
        return val

    def clean_state(self):
        val = self.cleaned_data.get('state', '').strip()
        if len(val) < 2:
            raise ValidationError('Please enter a valid state / province.')
        if not re.match(r"^[A-Za-z\s.'-]+$", val):
            raise ValidationError('State / Province can only contain letters and spaces.')
        return val

    def clean_pincode(self):
        val = self.cleaned_data.get('pincode', '').strip()
        # Clean spaces and dashes
        cleaned = re.sub(r'[\s\-]', '', val)
        if not re.match(r'^[1-9][0-9]{5}$', cleaned):
            raise ValidationError('Please enter a valid 6-digit Indian PIN code (e.g., 560001).')
        return cleaned


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ['rating', 'comment']
        widgets = {
            'rating': forms.Select(attrs={'class': 'form-select'}),
            'comment': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 4, 'placeholder': 'Share your honest feedback about this product...'}),
        }


class CheckoutForm(forms.Form):
    customer_name = forms.CharField(
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Full Name'})
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Email Address'})
    )
    phone = forms.CharField(
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Phone Number'})
    )
    address = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Street Address, Apartment, Suite'})
    )
    city = forms.CharField(
        max_length=100,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'City'})
    )
    state = forms.CharField(
        max_length=100,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'State / Province'})
    )
    pincode = forms.CharField(
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'PIN / Postal Code'})
    )


class CustomerRegistrationForm(forms.Form):
    full_name = forms.CharField(
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Full Name', 'autocomplete': 'name'})
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Email Address', 'autocomplete': 'email'})
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Phone Number (Optional)', 'autocomplete': 'tel'})
    )
    password = forms.CharField(
        required=True,
        min_length=6,
        widget=forms.PasswordInput(attrs={'class': 'form-input', 'placeholder': 'Create Password (min 6 characters)'})
    )
    confirm_password = forms.CharField(
        required=True,
        widget=forms.PasswordInput(attrs={'class': 'form-input', 'placeholder': 'Confirm Password'})
    )

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('password')
        p2 = cleaned_data.get('confirm_password')
        if p1 and p2 and p1 != p2:
            raise ValidationError("Passwords do not match. Please verify and re-enter.")
        return cleaned_data


class SellerRegistrationForm(forms.Form):
    company_name = forms.CharField(
        max_length=200,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Company Name (e.g. ABC Fashion Pvt Ltd)'})
    )
    owner_name = forms.CharField(
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Company Owner / Admin Name'})
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Official Company Email'})
    )
    phone = forms.CharField(
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': '+91 Phone Number'})
    )
    address = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Official Company Registered Address / City / Pincode'})
    )
    description = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Brief description of your company and the products you manufacture or sell'})
    )
    logo_url = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Company Logo Image URL (Optional)'})
    )

    def clean_logo_url(self):
        val = (self.cleaned_data.get('logo_url') or '').strip()
        if not val:
            return ''
        lower = val.lower()
        if not (lower.startswith('https://') or lower.startswith('http://') or (val.startswith('/') and not val.startswith('//'))):
            raise ValidationError("Logo URL must be a valid http(s) URL or relative path.")
        return val


class SellerProductForm(forms.Form):
    name = forms.CharField(
        max_length=255,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Product Title (e.g. CSK Jersey Match Replica)'})
    )
    category_id = forms.IntegerField(
        required=True,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    brand = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Brand Name (Defaults to Company Name)'})
    )
    price = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=True,
        widget=forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Price (₹)', 'step': '0.01'})
    )
    discount_price = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Discounted Price (₹, optional)', 'step': '0.01'})
    )
    stock_quantity = forms.IntegerField(
        required=True,
        initial=10,
        widget=forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Available Stock Quantity'})
    )
    status = forms.ChoiceField(
        choices=[('Active', 'Active (Visible on Storefront)'), ('Inactive', 'Inactive (Draft / Hidden)')],
        initial='Active',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    material = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Material / Fabric (e.g. 100% Dry-Fit Polyester)'})
    )
    image_url = forms.CharField(
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Primary Image URL'})
    )
    description = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 4, 'placeholder': 'Detailed product description, specifications, and sizing info'})
    )


class CompanyProfileForm(forms.Form):
    name = forms.CharField(
        max_length=200,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Company Name'})
    )
    owner_name = forms.CharField(
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Owner / Admin Name'})
    )
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'Email Address'})
    )
    phone = forms.CharField(
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Phone Number'})
    )
    address = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Registered Address'})
    )
    description = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={'class': 'form-textarea', 'rows': 4, 'placeholder': 'Company Description'})
    )
    logo_url = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Logo URL'})
    )

