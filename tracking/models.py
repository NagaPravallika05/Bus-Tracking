from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class BusLocation(models.Model):
    """Stores GPS location pings for buses with explicit real vs. simulated flag."""

    class Source(models.TextChoices):
        GPS = 'GPS', 'Driver Device GPS'
        SIMULATION = 'SIMULATION', 'Development Simulation'
        ADMIN = 'ADMIN', 'Admin Manual'

    bus = models.ForeignKey(
        'buses.Bus',
        on_delete=models.CASCADE,
        related_name='locations',
    )
    trip = models.ForeignKey(
        'trips.Trip',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='locations',
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    speed_kmh = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    heading = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    accuracy_m = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    source = models.CharField(
        max_length=16,
        choices=Source.choices,
        default=Source.GPS,
    )
    is_simulated = models.BooleanField(default=False, db_index=True)
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-recorded_at']
        indexes = [
            models.Index(fields=['bus', '-recorded_at'], name='idx_bus_loc_latest'),
        ]

    @property
    def age_seconds(self) -> int:
        delta = timezone.now() - self.recorded_at
        return max(0, int(delta.total_seconds()))

    @property
    def freshness(self) -> str:
        """Returns 'live', 'stale', or 'offline' based on configured thresholds."""
        age = self.age_seconds
        if age <= settings.GPS_STALE_SECONDS:
            return 'live'
        if age <= settings.GPS_OFFLINE_SECONDS:
            return 'stale'
        return 'offline'

    def __str__(self) -> str:
        tag = ' [SIM]' if self.is_simulated else ''
        return f'{self.bus.bus_code}{tag} ({self.latitude}, {self.longitude}) @ {self.recorded_at:%H:%M:%S}'
