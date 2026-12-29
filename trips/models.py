from django.db import models
from django.utils import timezone


class Trip(models.Model):
    """A scheduled or live bus journey along a route."""

    class Shift(models.TextChoices):
        MORNING = 'MORNING', 'Morning Shift'
        AFTERNOON = 'AFTERNOON', 'Afternoon Shift'
        EVENING = 'EVENING', 'Evening Shift'

    class Status(models.TextChoices):
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        BOARDING = 'BOARDING', 'Boarding'
        ACTIVE = 'ACTIVE', 'Active'
        PAUSED = 'PAUSED', 'Paused'
        DELAYED = 'DELAYED', 'Delayed'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    bus = models.ForeignKey(
        'buses.Bus',
        on_delete=models.CASCADE,
        related_name='trips',
    )
    route = models.ForeignKey(
        'routes.Route',
        on_delete=models.CASCADE,
        related_name='trips',
    )
    driver = models.ForeignKey(
        'accounts.DriverProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='trips',
    )
    shift = models.CharField(
        max_length=16,
        choices=Shift.choices,
        default=Shift.MORNING,
    )
    journey_date = models.DateField(default=timezone.localdate, db_index=True)
    scheduled_start = models.TimeField()
    scheduled_end = models.TimeField()
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
    )
    delay_minutes = models.PositiveSmallIntegerField(default=0)
    is_simulation = models.BooleanField(default=False)
    notes = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['scheduled_start', 'bus__bus_code']

    def __str__(self) -> str:
        return f'{self.bus.bus_code} · {self.route.route_code} ({self.scheduled_start:%H:%M}) [{self.get_status_display()}]'


class StudentJourney(models.Model):
    """Tracks recently viewed and selected bus journeys for each student."""

    class Status(models.TextChoices):
        VIEWED = 'VIEWED', 'Viewed'
        SELECTED = 'SELECTED', 'Selected'
        COMPLETED = 'COMPLETED', 'Completed'

    student = models.ForeignKey(
        'accounts.StudentProfile',
        on_delete=models.CASCADE,
        related_name='journeys',
    )
    bus = models.ForeignKey(
        'buses.Bus',
        on_delete=models.CASCADE,
        related_name='student_journeys',
    )
    trip = models.ForeignKey(
        Trip,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='student_journeys',
    )
    pickup_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pickup_journeys',
    )
    destination_stop = models.ForeignKey(
        'routes.BusStop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='destination_journeys',
    )
    seat_code = models.CharField(max_length=8, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.VIEWED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self) -> str:
        return f'{self.student.student_id} — {self.bus.bus_code} ({self.get_status_display()})'
