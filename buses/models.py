from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Bus(models.Model):
    """College bus numbered 1–60 with configurable area, route, and driver assignment."""

    class Status(models.TextChoices):
        ON_TIME = 'ON_TIME', 'On Time'
        ARRIVING = 'ARRIVING', 'Arriving Soon'
        DELAYED = 'DELAYED', 'Delayed'
        FULL = 'FULL', 'Full'
        MAINTENANCE = 'MAINTENANCE', 'Maintenance'
        OFFLINE = 'OFFLINE', 'Offline'

    bus_number = models.PositiveSmallIntegerField(
        unique=True,
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(60)],
        help_text='Unique bus number between 1 and 60.',
    )
    bus_code = models.CharField(max_length=20, unique=True)
    registration_number = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=80)
    assigned_area = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text='Configurable village/town/corridor area served by this bus.',
    )
    total_capacity = models.PositiveSmallIntegerField(
        default=45,
        validators=[MinValueValidator(1)],
    )
    assigned_driver = models.OneToOneField(
        'accounts.DriverProfile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_bus',
    )
    assigned_route = models.ForeignKey(
        'routes.Route',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='buses',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OFFLINE,
        db_index=True,
    )
    status_note = models.CharField(max_length=80, blank=True)
    delay_minutes = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['bus_number', 'bus_code']
        verbose_name_plural = 'Buses'

    @property
    def display_label(self) -> str:
        if self.bus_number:
            return f'Bus {self.bus_number}'
        return self.name or self.bus_code

    @property
    def occupancy(self):
        return getattr(self, 'seat_occupancy', None)

    @property
    def occupied_seats(self) -> int:
        occ = self.occupancy
        return occ.occupied_seats if occ else 0

    @property
    def reserved_seats(self) -> int:
        occ = self.occupancy
        return occ.reserved_seats if occ else 0

    @property
    def available_seats(self) -> int:
        occ = self.occupancy
        if occ:
            return occ.available_seats
        return self.total_capacity

    @property
    def occupancy_percent(self) -> int:
        if self.total_capacity <= 0:
            return 0
        used = self.occupied_seats + self.reserved_seats
        return min(100, round((used / self.total_capacity) * 100))

    @property
    def display_status(self) -> str:
        if self.status == self.Status.DELAYED and self.delay_minutes:
            return f'{self.delay_minutes} min Delay'
        if self.available_seats == 0 and self.status not in (
            self.Status.MAINTENANCE,
            self.Status.OFFLINE,
        ):
            return 'Full'
        return self.get_status_display()

    @property
    def status_variant(self) -> str:
        if self.status in (self.Status.FULL,) or (
            self.available_seats == 0
            and self.status not in (self.Status.MAINTENANCE, self.Status.OFFLINE)
        ):
            return 'error'
        if self.status in (self.Status.DELAYED, self.Status.MAINTENANCE):
            return 'warning'
        if self.status in (self.Status.ON_TIME, self.Status.ARRIVING):
            return 'success'
        return 'neutral'

    def generate_seats(self):
        """Ensure Seat rows match total_capacity using a 2+2 coach layout (extra back seat)."""
        existing_count = self.seats.count()
        if existing_count == self.total_capacity:
            return
        self.seats.all().delete()
        cols = ['A', 'B', 'C', 'D']
        created = 0
        row = 1
        to_create = []
        while created < self.total_capacity:
            remaining = self.total_capacity - created
            row_cols = ['A', 'B', 'C', 'D', 'E'] if remaining == 5 else cols[:min(4, remaining)]
            for idx, col in enumerate(row_cols):
                seat_type = (
                    Seat.SeatType.WINDOW
                    if idx == 0 or idx == len(row_cols) - 1
                    else Seat.SeatType.MIDDLE if len(row_cols) == 5 and idx == 2
                    else Seat.SeatType.AISLE
                )
                to_create.append(
                    Seat(
                        bus=self,
                        seat_code=f'{row}{col}',
                        row_number=row,
                        col_label=col,
                        seat_type=seat_type,
                        status=Seat.SeatStatus.AVAILABLE,
                    )
                )
                created += 1
            row += 1
        Seat.objects.bulk_create(to_create)

    def save(self, *args, **kwargs):
        if self.bus_number:
            if not self.bus_code or self.bus_code.startswith('BUS-'):
                self.bus_code = f'Bus {self.bus_number}'
            self.name = f'Bus {self.bus_number}'
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        area = f' — {self.assigned_area}' if self.assigned_area else ''
        return f'{self.display_label}{area} ({self.registration_number})'


class Seat(models.Model):
    """Individual physical seat inside a bus coach floor plan."""

    class SeatType(models.TextChoices):
        WINDOW = 'WINDOW', 'Window'
        AISLE = 'AISLE', 'Aisle'
        MIDDLE = 'MIDDLE', 'Middle'

    class SeatStatus(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        OCCUPIED = 'OCCUPIED', 'Occupied'
        RESERVED = 'RESERVED', 'Reserved'
        UNAVAILABLE = 'UNAVAILABLE', 'Unavailable'

    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, related_name='seats')
    seat_code = models.CharField(max_length=8)
    row_number = models.PositiveSmallIntegerField()
    col_label = models.CharField(max_length=2)
    seat_type = models.CharField(
        max_length=10,
        choices=SeatType.choices,
        default=SeatType.AISLE,
    )
    status = models.CharField(
        max_length=12,
        choices=SeatStatus.choices,
        default=SeatStatus.AVAILABLE,
        db_index=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['row_number', 'col_label']
        constraints = [
            models.UniqueConstraint(
                fields=['bus', 'seat_code'],
                name='unique_bus_seat_code',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.bus.bus_code} · {self.seat_code} ({self.get_status_display()})'
