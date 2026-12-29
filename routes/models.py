from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class BusStop(models.Model):
    """Physical pickup/drop-off stop with real geographic coordinates."""

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    short_name = models.CharField(max_length=40, blank=True)
    landmark = models.CharField(max_length=160, blank=True)
    village_town = models.CharField(max_length=80, blank=True, default='')
    district = models.CharField(max_length=80, blank=True, default='West Godavari')
    state = models.CharField(max_length=80, blank=True, default='Andhra Pradesh')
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
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    @property
    def label(self) -> str:
        return self.short_name or self.name

    def __str__(self) -> str:
        return f'{self.name} ({self.code})'


class Route(models.Model):
    """College bus route supporting multiple buses and ordered stops."""

    route_code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=160)
    start_location = models.CharField(max_length=120)
    destination = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    color_hex = models.CharField(max_length=7, default='#0D5C63')
    geometry_json = models.TextField(blank=True, default='')
    geometry_source = models.CharField(max_length=24, blank=True, default='')
    estimated_distance_km = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    estimated_duration_min = models.PositiveIntegerField(null=True, blank=True)
    annual_transport_fee = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Editable default route transport fee for the academic year (INR).',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['route_code']

    @property
    def display_title(self) -> str:
        return f'{self.route_code}: {self.start_location} — {self.destination}'

    def ordered_stops(self):
        return self.route_stops.select_related('stop').order_by('sequence_order')

    def stop_count(self) -> int:
        return self.route_stops.count()

    def invalidate_geometry_cache(self):
        self.geometry_json = ''
        self.geometry_source = ''
        self.estimated_distance_km = None
        self.estimated_duration_min = None
        self.save(update_fields=[
            'geometry_json',
            'geometry_source',
            'estimated_distance_km',
            'estimated_duration_min',
            'updated_at',
        ])

    def __str__(self) -> str:
        return self.display_title


class RouteStop(models.Model):
    """Ordered mapping of stops belonging to a route."""

    route = models.ForeignKey(
        Route,
        on_delete=models.CASCADE,
        related_name='route_stops',
    )
    stop = models.ForeignKey(
        BusStop,
        on_delete=models.CASCADE,
        related_name='route_memberships',
    )
    sequence_order = models.PositiveIntegerField()
    scheduled_offset_minutes = models.PositiveIntegerField(default=0)
    distance_from_start_km = models.DecimalField(max_digits=6, decimal_places=2, default=0)

    class Meta:
        ordering = ['route', 'sequence_order']
        constraints = [
            models.UniqueConstraint(
                fields=['route', 'sequence_order'],
                name='unique_route_sequence_order',
            ),
            models.UniqueConstraint(
                fields=['route', 'stop'],
                name='unique_route_stop',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.route.route_code} #{self.sequence_order}: {self.stop.name}'


class TransitConfig(models.Model):
    """Admin-editable college destination & default regional map settings."""

    college_name = models.CharField(
        max_length=160,
        default='College Campus — Tadepalligudem, West Godavari, AP',
    )
    college_latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        default=16.814500,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    college_longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        default=81.526900,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    pickup_match_radius_km = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=2.50,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Transit Configuration'
        verbose_name_plural = 'Transit Configuration'

    @classmethod
    def get_solo(cls):
        from django.conf import settings
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'college_name': settings.COLLEGE_NAME,
                'college_latitude': settings.COLLEGE_LATITUDE,
                'college_longitude': settings.COLLEGE_LONGITUDE,
                'pickup_match_radius_km': settings.PICKUP_MATCH_RADIUS_KM,
            },
        )
        return obj

    def __str__(self) -> str:
        return f'{self.college_name} ({self.college_latitude}, {self.college_longitude})'


class TransportFee(models.Model):
    """Configurable location/route-based transport fee editable by Head of Bus Department."""

    academic_year = models.CharField(max_length=16, default='2026-27', db_index=True)
    stop = models.ForeignKey(
        BusStop,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='transport_fees',
    )
    route = models.ForeignKey(
        Route,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='transport_fees',
    )
    amount = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text='Transport fee in INR (editable by Head of Bus Department).',
    )
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=160, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['academic_year', 'route__route_code', 'stop__name']
        constraints = [
            models.UniqueConstraint(
                fields=['academic_year', 'stop'],
                condition=models.Q(stop__isnull=False),
                name='unique_fee_per_stop_year',
            ),
        ]

    def __str__(self) -> str:
        target = self.stop.name if self.stop else (self.route.route_code if self.route else 'Unassigned')
        return f'{target} ({self.academic_year}): INR {self.amount}'
