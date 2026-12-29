import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class SeatOccupancy(models.Model):
    """Authoritative dynamic seat count record for each bus."""

    class Source(models.TextChoices):
        DRIVER = 'DRIVER', 'Driver Update'
        ADMIN = 'ADMIN', 'Admin Update'
        RESERVATION = 'RESERVATION', 'Student Selection'
        AUTO = 'AUTO', 'Sensor / Automatic'

    bus = models.OneToOneField(
        'buses.Bus',
        on_delete=models.CASCADE,
        related_name='seat_occupancy',
    )
    total_seats = models.PositiveSmallIntegerField(default=45)
    occupied_seats = models.PositiveSmallIntegerField(default=0)
    reserved_seats = models.PositiveSmallIntegerField(default=0)
    source = models.CharField(
        max_length=16,
        choices=Source.choices,
        default=Source.ADMIN,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='seat_updates',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Seat occupancies'
        constraints = [
            models.CheckConstraint(
                condition=Q(occupied_seats__gte=0),
                name='seat_occ_non_negative',
            ),
            models.CheckConstraint(
                condition=Q(reserved_seats__gte=0),
                name='seat_res_non_negative',
            ),
            models.CheckConstraint(
                condition=Q(occupied_seats__lte=F('total_seats')),
                name='seat_occ_lte_total',
            ),
            models.CheckConstraint(
                condition=Q(reserved_seats__lte=F('total_seats')),
                name='seat_res_lte_total',
            ),
            models.CheckConstraint(
                condition=Q(occupied_seats__lte=F('total_seats') - F('reserved_seats')),
                name='seat_occ_plus_res_lte_total',
            ),
        ]

    @property
    def available_seats(self) -> int:
        return max(0, self.total_seats - self.occupied_seats - self.reserved_seats)

    def clean(self):
        if self.occupied_seats < 0 or self.reserved_seats < 0:
            raise ValidationError('Seat counts cannot be negative.')
        if self.occupied_seats + self.reserved_seats > self.total_seats:
            raise ValidationError(
                f'Occupied ({self.occupied_seats}) + Reserved ({self.reserved_seats}) '
                f'cannot exceed total capacity ({self.total_seats}).'
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f'{self.bus.bus_code}: {self.available_seats} avail / '
            f'{self.occupied_seats} occ / {self.reserved_seats} res (of {self.total_seats})'
        )


def generate_booking_code() -> str:
    date_part = timezone.localdate().strftime('%Y%m%d')
    rand_part = uuid.uuid4().hex[:6].upper()
    return f'BK-{date_part}-{rand_part}'


class SeatReservation(models.Model):
    """Complete seat reservation record with unique Booking ID and lifecycle statuses."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        CANCELLED = 'CANCELLED', 'Cancelled'
        COMPLETED = 'COMPLETED', 'Completed'

    booking_code = models.CharField(
        max_length=24,
        unique=True,
        null=True,
        blank=True,
        editable=False,
    )
    student = models.ForeignKey(
        'accounts.StudentProfile',
        on_delete=models.CASCADE,
        related_name='seat_reservations',
    )
    bus = models.ForeignKey(
        'buses.Bus',
        on_delete=models.CASCADE,
        related_name='seat_reservations',
    )
    route = models.ForeignKey(
        'routes.Route',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='seat_reservations',
    )
    trip = models.ForeignKey(
        'trips.Trip',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='seat_reservations',
    )
    seat = models.ForeignKey(
        'buses.Seat',
        on_delete=models.CASCADE,
        related_name='reservations',
    )
    pickup_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reservation_pickups',
    )
    destination_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reservation_destinations',
    )
    journey_date = models.DateField(default=timezone.localdate, db_index=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.CONFIRMED,
        db_index=True,
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['bus', 'seat', 'journey_date'],
                condition=Q(status__in=['PENDING', 'CONFIRMED']),
                name='unique_active_seat_booking_per_date',
            ),
        ]

    @property
    def is_cancellable(self) -> bool:
        return self.status in (self.Status.PENDING, self.Status.CONFIRMED)

    def save(self, *args, **kwargs):
        if not self.booking_code:
            for _ in range(5):
                candidate = generate_booking_code()
                if not SeatReservation.objects.filter(booking_code=candidate).exists():
                    self.booking_code = candidate
                    break
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f'{self.booking_code} · {self.student.student_id} → {self.bus.bus_code} Seat {self.seat.seat_code}'


class BookingHistory(models.Model):
    """Immutable audit log of reservation lifecycle transitions."""

    class Action(models.TextChoices):
        CREATED = 'CREATED', 'Reservation Created'
        CONFIRMED = 'CONFIRMED', 'Booking Confirmed'
        CANCELLED = 'CANCELLED', 'Booking Cancelled'
        COMPLETED = 'COMPLETED', 'Journey Completed'

    reservation = models.ForeignKey(
        SeatReservation,
        on_delete=models.CASCADE,
        related_name='history',
    )
    action = models.CharField(max_length=16, choices=Action.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='booking_actions',
    )
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Booking histories'

    def __str__(self) -> str:
        return f'{self.reservation.booking_code}: {self.get_action_display()}'
