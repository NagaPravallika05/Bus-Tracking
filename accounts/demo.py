"""Secure Client Demo Mode helpers — strictly isolated synthetic accounts, zero exposed passwords."""
import hmac
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import DepartmentHeadProfile, User

DEMO_EMAIL_DOMAIN = 'test.campustransit.local'
DEMO_HEAD_EMAIL = f'hod.demo@{DEMO_EMAIL_DOMAIN}'

DEMO_ROLES = {
    'student': {
        'key': 'student',
        'email': f'ananya.t01@{DEMO_EMAIL_DOMAIN}',
        'expected_role': User.Role.STUDENT,
        'title': 'Student Demo (Paid)',
        'subtitle': 'Approved Pattempalem stop · R-NORTH · Bus 1 & Bus 5',
        'description': 'Explore eligible buses, live GPS tracking, ETA comparison, seat selection, and My Bookings.',
        'icon': 'school',
        'badge': 'Active Account',
    },
    'student_unpaid': {
        'key': 'student_unpaid',
        'email': f'bhavana.t11@{DEMO_EMAIL_DOMAIN}',
        'expected_role': User.Role.STUDENT,
        'title': 'Student Demo (Unpaid)',
        'subtitle': 'Pending transport fee · Booking locked',
        'description': 'Verify how the system blocks seat reservations until payment verification completes.',
        'icon': 'lock',
        'badge': 'Fee Pending',
    },
    'driver': {
        'key': 'driver',
        'email': f'drv_ramesh@{DEMO_EMAIL_DOMAIN}',
        'expected_role': User.Role.DRIVER,
        'title': 'Driver Demo (Bus 1)',
        'subtitle': 'Mobile-first console · 9000000101 · R-NORTH',
        'description': 'Test Start/End Trip controls, Simulation GPS updates, passenger list, and seat counters.',
        'icon': 'directions_bus',
        'badge': 'Bus 1 Driver',
    },
    'head': {
        'key': 'head',
        'email': DEMO_HEAD_EMAIL,
        'expected_role': User.Role.ADMIN,
        'title': 'Head of Bus Department Demo',
        'subtitle': 'Read-only sandbox · Fleet & routes overview',
        'description': 'Tour analytics, fleet status, routes, stops, schedules, live map, and demo reservations safely.',
        'icon': 'admin_panel_settings',
        'badge': 'Read-Only Sandbox',
    },
}


def is_demo_user(user) -> bool:
    """Return True if the authenticated user is a synthetic Client Demo account."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    email = (getattr(user, 'email', '') or '').strip().lower()
    return email.endswith(f'@{DEMO_EMAIL_DOMAIN}')


def is_demo_head(user) -> bool:
    return bool(is_demo_user(user) and getattr(user, 'is_admin_role', False))


def is_client_demo_enabled() -> bool:
    """Client Demo Mode requires explicit opt-in + access code in production."""
    if not getattr(settings, 'CLIENT_DEMO_ENABLED', False):
        return False
    if not settings.DEBUG and not getattr(settings, 'CLIENT_DEMO_ACCESS_CODE', '').strip():
        return False
    return True


def requires_demo_access_code() -> bool:
    return bool(getattr(settings, 'CLIENT_DEMO_ACCESS_CODE', '').strip())


def verify_demo_access_code(submitted: str) -> bool:
    expected = (getattr(settings, 'CLIENT_DEMO_ACCESS_CODE', '') or '').strip()
    if not expected:
        return bool(settings.DEBUG)
    candidate = (submitted or '').strip()
    if not candidate:
        return False
    return hmac.compare_digest(candidate.encode('utf-8'), expected.encode('utf-8'))


def ensure_demo_head_account() -> User:
    """Create/return the restricted non-superuser Demo Head account with an unusable random password."""
    with transaction.atomic():
        user, created = User.objects.get_or_create(
            email=DEMO_HEAD_EMAIL,
            defaults={
                'username': 'hod_demo_readonly',
                'first_name': 'Demo Head',
                'last_name': '(Read-Only)',
                'phone': '9000000999',
                'role': User.Role.ADMIN,
                'is_staff': False,
                'is_superuser': False,
                'is_active': True,
            },
        )
        # Guarantee restricted flags & no reusable password on every access.
        changed = []
        if user.is_superuser:
            user.is_superuser = False
            changed.append('is_superuser')
        if user.is_staff:
            user.is_staff = False
            changed.append('is_staff')
        if user.role != User.Role.ADMIN:
            user.role = User.Role.ADMIN
            changed.append('role')
        if not user.is_active:
            user.is_active = True
            changed.append('is_active')
        if created:
            user.password = make_password(secrets.token_urlsafe(32))
            changed.append('password')
        if changed:
            user.save(update_fields=changed)

        DepartmentHeadProfile.objects.get_or_create(
            user=user,
            defaults={
                'employee_id': 'HOD-DEMO-001',
                'department': 'Transport Demo Sandbox',
                'office_location': 'Client Demo Environment',
            },
        )
        return user


def get_demo_user(role_key: str) -> User | None:
    meta = DEMO_ROLES.get((role_key or '').strip().lower())
    if not meta:
        return None
    if meta['key'] == 'head':
        return ensure_demo_head_account()
    return User.objects.filter(
        email__iexact=meta['email'],
        role=meta['expected_role'],
        is_active=True,
    ).first()


def ensure_demo_data_fresh(*, refresh_gps: bool = True) -> None:
    """
    Keep ONLY synthetic Client Demo trips, reservations, and simulated GPS pings fresh
    for the current day so clients never see an empty dashboard as calendar days pass.

    Strictly scoped to @test.campustransit.local demo accounts and is_simulated=True GPS rows.
    Never modifies real students, real drivers, real bookings, or real GPS telemetry.
    """
    from buses.models import Bus
    from seats.models import SeatReservation
    from tracking.models import BusLocation
    from trips.models import Trip

    today = timezone.localdate()
    demo_domain_suffix = f'@{DEMO_EMAIL_DOMAIN}'
    open_statuses = [
        Trip.Status.SCHEDULED,
        Trip.Status.BOARDING,
        Trip.Status.ACTIVE,
        Trip.Status.DELAYED,
    ]

    # 1. Roll stale open DEMO trips forward to today (fast no-op when today already has open demo trips).
    demo_trips = Trip.objects.filter(
        bus__assigned_driver__user__email__iendswith=demo_domain_suffix,
        status__in=open_statuses,
    )
    if not demo_trips.filter(journey_date=today).exists():
        # Find the latest past active demo day to preserve relative offsets (today vs tomorrow).
        latest_past = (
            demo_trips.filter(journey_date__lt=today)
            .order_by('-journey_date')
            .values_list('journey_date', flat=True)
            .first()
        )
        if latest_past is not None:
            # Prefer rolling the main active/boarding day (not an isolated +1 scheduled day) to today.
            latest_active = (
                demo_trips.filter(
                    journey_date__lt=today,
                    status__in=[Trip.Status.ACTIVE, Trip.Status.BOARDING, Trip.Status.DELAYED],
                )
                .order_by('-journey_date')
                .values_list('journey_date', flat=True)
                .first()
            )
            anchor = latest_active or latest_past
            delta_days = (today - anchor).days
            if delta_days > 0:
                delta = timedelta(days=delta_days)
                with transaction.atomic():
                    for trip in demo_trips.filter(journey_date__lt=today):
                        trip.journey_date = trip.journey_date + delta
                        update_fields = ['journey_date']
                        if trip.actual_start:
                            trip.actual_start = trip.actual_start + delta
                            update_fields.append('actual_start')
                        trip.save(update_fields=update_fields)

    # 2. Roll stale active DEMO student reservations forward so My Bookings & Driver Passenger List stay populated.
    stale_demo_res = list(
        SeatReservation.objects.filter(
            student__user__email__iendswith=demo_domain_suffix,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
            journey_date__lt=today,
        )
    )
    for res in stale_demo_res:
        conflict = SeatReservation.objects.filter(
            bus_id=res.bus_id,
            seat_id=res.seat_id,
            journey_date=today,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        ).exists()
        if not conflict:
            try:
                res.journey_date = today
                res.save(update_fields=['journey_date', 'updated_at'])
            except IntegrityError:
                pass

    # 3. Refresh ONLY simulated GPS timestamps for demo buses so Live Tracking / ETA look active
    # while remaining clearly labelled is_simulated=True.
    if refresh_gps:
        now = timezone.now()
        stale_cutoff = now - timedelta(seconds=15)
        demo_bus_ids = list(
            Bus.objects.filter(
                assigned_driver__user__email__iendswith=demo_domain_suffix,
                is_active=True,
            ).values_list('id', flat=True)
        )
        if demo_bus_ids:
            BusLocation.objects.filter(
                bus_id__in=demo_bus_ids,
                is_simulated=True,
                source=BusLocation.Source.SIMULATION,
                recorded_at__lt=stale_cutoff,
            ).update(recorded_at=now)
