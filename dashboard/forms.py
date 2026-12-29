from django import forms
from django.contrib.auth import get_user_model
from accounts.models import DriverProfile, StudentProfile
from buses.models import Bus
from routes.models import BusStop, Route, RouteStop
from trips.models import Trip

User = get_user_model()


class StudentRegistrationForm(forms.Form):
    full_name = forms.CharField(max_length=120, label='Full Name')
    student_id = forms.CharField(max_length=32, label='Student ID / Roll Number')
    email = forms.EmailField(label='College Email')
    phone = forms.CharField(max_length=20, label='Phone Number')
    department = forms.CharField(max_length=100, label='Department', initial='Computer Science')
    year_of_study = forms.IntegerField(min_value=1, max_value=6, label='Year of Study', initial=2)
    password = forms.CharField(widget=forms.PasswordInput, min_length=6, label='Password')
    confirm_password = forms.CharField(widget=forms.PasswordInput, min_length=6, label='Confirm Password')

    def clean_student_id(self):
        sid = self.cleaned_data['student_id'].strip().upper()
        if StudentProfile.objects.filter(student_id__iexact=sid).exists():
            raise forms.ValidationError('This Student ID / Roll Number is already registered.')
        return sid

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this college email already exists.')
        return email

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if len(digits) < 10:
            raise forms.ValidationError('Please enter a valid 10-digit phone number.')
        return phone

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get('password')
        cpw = cleaned.get('confirm_password')
        if pw and cpw and pw != cpw:
            raise forms.ValidationError('Passwords do not match.')
        return cleaned


class StudentProfileUpdateForm(forms.ModelForm):
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)

    class Meta:
        model = StudentProfile
        fields = ['department', 'year_of_study', 'default_pickup_stop', 'default_destination_stop']

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user:
            self.fields['first_name'].initial = user.first_name
            self.fields['last_name'].initial = user.last_name
            self.fields['email'].initial = user.email
            self.fields['phone'].initial = user.phone
        # Prevent students from independently modifying their approved pickup stop after payment verification.
        if self.instance and getattr(self.instance, 'is_pickup_locked', False):
            self.fields['default_pickup_stop'].disabled = True
            self.fields['default_pickup_stop'].help_text = (
                'Locked after payment verification. Use the Pickup Change Request form below.'
            )

    def clean_default_pickup_stop(self):
        if self.instance and getattr(self.instance, 'is_pickup_locked', False):
            return self.instance.default_pickup_stop
        return self.cleaned_data.get('default_pickup_stop')


class BusForm(forms.ModelForm):
    class Meta:
        model = Bus
        fields = [
            'bus_number',
            'bus_code',
            'registration_number',
            'name',
            'assigned_area',
            'total_capacity',
            'assigned_route',
            'assigned_driver',
            'status',
            'delay_minutes',
            'is_active',
        ]
        help_texts = {
            'bus_number': 'Unique bus number (1 to 60).',
            'assigned_area': 'Village, town, or corridor area served.',
        }


class DriverCreateForm(forms.Form):
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60)
    username = forms.CharField(max_length=60)
    email = forms.EmailField(required=False)
    phone = forms.CharField(max_length=20, label='Mobile Number (Driver Login)')
    employee_id = forms.CharField(max_length=32)
    license_number = forms.CharField(max_length=40)
    experience_years = forms.IntegerField(min_value=0, max_value=50, initial=5)
    password = forms.CharField(widget=forms.PasswordInput, min_length=6, label='Password')

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('Username already exists.')
        return username

    def clean_phone(self):
        from accounts.auth_utils import find_driver_by_mobile, normalize_phone_digits
        phone = self.cleaned_data['phone'].strip()
        if len(normalize_phone_digits(phone)) < 10:
            raise forms.ValidationError('Enter a valid 10-digit mobile number for driver login.')
        if find_driver_by_mobile(phone):
            raise forms.ValidationError('A driver account with this mobile number already exists.')
        return phone


class RouteForm(forms.ModelForm):
    class Meta:
        model = Route
        fields = ['route_code', 'name', 'start_location', 'destination', 'description', 'color_hex', 'is_active']


class BusStopForm(forms.ModelForm):
    class Meta:
        model = BusStop
        fields = ['code', 'name', 'short_name', 'landmark', 'latitude', 'longitude', 'is_verified', 'is_active']


class RouteStopForm(forms.ModelForm):
    class Meta:
        model = RouteStop
        fields = ['route', 'stop', 'sequence_order', 'scheduled_offset_minutes', 'distance_from_start_km']


class TripForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ['bus', 'route', 'driver', 'shift', 'scheduled_start', 'scheduled_end', 'status', 'delay_minutes', 'notes']
        widgets = {
            'scheduled_start': forms.TimeInput(attrs={'type': 'time'}),
            'scheduled_end': forms.TimeInput(attrs={'type': 'time'}),
        }
