"""Secure Client Demo Mode helpers — strictly isolated synthetic accounts, zero exposed passwords."""
import hmac
import secrets
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction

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
