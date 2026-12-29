from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model supporting Student, Driver, and Head of Bus Department roles."""

    class Role(models.TextChoices):
        STUDENT = 'STUDENT', 'Student'
        ADMIN = 'ADMIN', 'Head of Bus Department'
        DRIVER = 'DRIVER', 'Driver'

    role = models.CharField(
        max_length=16,
        choices=Role.choices,
        default=Role.STUDENT,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True, db_index=True)

    @property
    def is_student(self) -> bool:
        return self.role == self.Role.STUDENT

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_department_head(self) -> bool:
        return self.is_admin_role

    @property
    def is_driver(self) -> bool:
        return self.role == self.Role.DRIVER

    @property
    def display_name(self) -> str:
        full = self.get_full_name().strip()
        return full or self.username

    @property
    def initials(self) -> str:
        parts = self.display_name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return self.display_name[:2].upper()

    def get_home_url(self) -> str:
        if self.is_admin_role:
            return '/admin-panel/'
        if self.is_driver:
            return '/driver/'
        return '/'

    def __str__(self) -> str:
        return f'{self.display_name} ({self.get_role_display()})'


class StudentProfile(models.Model):
    """Extended profile information for college students.

    Keep `student_id` (college roll number) strictly separate from
    `transport_student_id` (assigned only after transport fee verification).
    """

    class TransportStatus(models.TextChoices):
        PENDING_PAYMENT = 'PENDING_PAYMENT', 'Pending Payment'
        PAYMENT_SUBMITTED = 'PAYMENT_SUBMITTED', 'Payment Submitted'
        VERIFICATION_PENDING = 'VERIFICATION_PENDING', 'Verification Pending'
        ACTIVE = 'ACTIVE', 'Active (Paid & Verified)'
        REJECTED = 'REJECTED', 'Payment Rejected'
        FAILED = 'FAILED', 'Payment Failed'

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='student_profile',
    )
    student_id = models.CharField(max_length=32, unique=True, help_text='College Roll Number')
    transport_student_id = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        help_text='Official transport ID issued only after payment verification.',
    )
    transport_username = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        help_text='Assigned transport login username issued only after payment verification.',
    )
    transport_status = models.CharField(
        max_length=24,
        choices=TransportStatus.choices,
        default=TransportStatus.PENDING_PAYMENT,
        db_index=True,
    )
    is_transport_active = models.BooleanField(default=False, db_index=True)
    department = models.CharField(max_length=100, default='Computer Science')
    year_of_study = models.PositiveSmallIntegerField(default=1)
    default_pickup_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students_pickup',
    )
    default_destination_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students_destination',
    )
    assigned_route = models.ForeignKey(
        'routes.Route',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_students',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['student_id']

    @property
    def can_reserve_seats(self) -> bool:
        return bool(
            self.is_transport_active
            and self.transport_status == self.TransportStatus.ACTIVE
            and self.transport_student_id
        )

    @property
    def is_pickup_locked(self) -> bool:
        """Approved pickup location cannot be edited independently after payment verification."""
        return bool(self.can_reserve_seats and self.default_pickup_stop_id)

    @property
    def approved_pickup_stop(self):
        return self.default_pickup_stop if self.can_reserve_seats else None

    def __str__(self) -> str:
        tid = f' [{self.transport_student_id}]' if self.transport_student_id else ' [UNACTIVATED]'
        return f'{self.student_id}{tid} — {self.user.display_name}'


class DriverProfile(models.Model):
    """Extended profile information for college bus drivers."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='driver_profile',
    )
    employee_id = models.CharField(max_length=32, unique=True)
    license_number = models.CharField(max_length=40, unique=True)
    experience_years = models.PositiveSmallIntegerField(default=3)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['employee_id']

    def __str__(self) -> str:
        return f'{self.user.display_name} ({self.employee_id})'


class DepartmentHeadProfile(models.Model):
    """Extended profile for the Head of Bus Department (Super Administrator)."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='department_head_profile',
    )
    employee_id = models.CharField(max_length=32, unique=True)
    department = models.CharField(max_length=100, default='Transportation Department')
    office_location = models.CharField(max_length=120, blank=True, default='Main Admin Block')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Head of Bus Department Profile'
        verbose_name_plural = 'Head of Bus Department Profiles'

    def __str__(self) -> str:
        return f'{self.user.display_name} ({self.employee_id})'


class TransportPayment(models.Model):
    """Student location-based transport fee payment & Head verification workflow."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        PAYMENT_SUBMITTED = 'PAYMENT_SUBMITTED', 'Payment Submitted'
        VERIFICATION_PENDING = 'VERIFICATION_PENDING', 'Verification Pending'
        PAID_VERIFIED = 'PAID_VERIFIED', 'Paid and Verified'
        REJECTED = 'REJECTED', 'Payment Rejected'
        FAILED = 'FAILED', 'Payment Failed'

    payment_ref = models.CharField(max_length=40, unique=True)
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='transport_payments',
    )
    pickup_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.PROTECT,
        related_name='transport_payments',
    )
    route = models.ForeignKey(
        'routes.Route',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='transport_payments',
    )
    fee_config = models.ForeignKey(
        'routes.TransportFee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='payments',
    )
    academic_year = models.CharField(max_length=16, default='2026-27')
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_transport_payments',
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=240, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.payment_ref} · {self.student.student_id} — INR {self.amount} [{self.get_status_display()}]'


class PickupChangeRequest(models.Model):
    """Formal pickup location change request reviewed by Head of Bus Department."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending Review'
        PAYMENT_REQUIRED = 'PAYMENT_REQUIRED', 'Additional Payment Required'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='pickup_change_requests',
    )
    previous_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.PROTECT,
        related_name='pickup_changes_from',
    )
    requested_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.PROTECT,
        related_name='pickup_changes_to',
    )
    previous_fee = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    new_fee = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    fee_difference = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    additional_payment_paid = models.BooleanField(default=False)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    reason = models.CharField(max_length=240, blank=True, default='')
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_pickup_changes',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=240, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return (
            f'{self.student.student_id}: {self.previous_stop.name} → '
            f'{self.requested_stop.name} [{self.get_status_display()}]'
        )
