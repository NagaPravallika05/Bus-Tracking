"""Reusable, idempotent, transaction-safe synthetic test dataset seeder for CampusTransit.

Geographic focus: Tadepalligudem, West Godavari, Andhra Pradesh, India.
All coordinates for operational stops were verified via OpenStreetMap Nominatim.
Unverified candidate locations are stored with is_verified=False, is_active=False and
are NOT assigned to any route.

Usage:
    python manage.py seed_transport_test_data
    python manage.py seed_transport_test_data --reset
"""
from datetime import time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import (
    DepartmentHeadProfile,
    DriverProfile,
    StudentProfile,
    TransportPayment,
    User,
)
from buses.models import Bus, Seat
from routes.models import BusStop, Route, RouteStop, TransitConfig, TransportFee
from seats.models import BookingHistory, SeatOccupancy, SeatReservation
from tracking.models import BusLocation
from trips.models import StudentJourney, Trip

TEST_DOMAIN = 'test.campustransit.local'
ACADEMIC_YEAR = '2026-27'

# Real coordinates verified via OpenStreetMap Nominatim (bounded to Tadepalligudem / West Godavari).
VERIFIED_STOPS = [
    {
        'code': 'TPG-APSRTC',
        'name': 'Tadepalligudem APSRTC Bus Station',
        'short_name': 'APSRTC Bus Stn',
        'landmark': 'APSRTC Inner Road, Tadepalligudem',
        'village_town': 'Tadepalligudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.818692'),
        'longitude': Decimal('81.523537'),
        'fee': Decimal('9000.00'),
    },
    {
        'code': 'TPG-RLY',
        'name': 'Tadepalligudem Railway Station',
        'short_name': 'Railway Station',
        'landmark': 'Tadepalligudem - Eluru Road',
        'village_town': 'Tadepalligudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.810244'),
        'longitude': Decimal('81.526592'),
        'fee': Decimal('8500.00'),
    },
    {
        'code': 'TPG-CANAL',
        'name': 'Tadepalligudem Canal Bus Stop',
        'short_name': 'Canal Bus Stop',
        'landmark': 'Tadepalligudem - Eluru Road, Juvvalapalem Area',
        'village_town': 'Tadepalligudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.807281'),
        'longitude': Decimal('81.532108'),
        'fee': Decimal('9500.00'),
    },
    {
        'code': 'PADALA',
        'name': 'Padala',
        'short_name': 'Padala',
        'landmark': 'Padala village main stop',
        'village_town': 'Padala',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.803397'),
        'longitude': Decimal('81.502368'),
        'fee': Decimal('12500.00'),
    },
    {
        'code': 'PENTAPADU',
        'name': 'Pentapadu Agraharam',
        'short_name': 'Pentapadu',
        'landmark': 'Pentapadu Agraharam, West Godavari',
        'village_town': 'Pentapadu',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.785383'),
        'longitude': Decimal('81.526069'),
        'fee': Decimal('12000.00'),
    },
    {
        'code': 'PEDATADEPALLI',
        'name': 'Pedatadepalli',
        'short_name': 'Pedatadepalli',
        'landmark': 'Pedatadepalli, Tadepalligudem',
        'village_town': 'Pedatadepalli',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.844188'),
        'longitude': Decimal('81.495394'),
        'fee': Decimal('13500.00'),
    },
    {
        'code': 'BADAMPUDI',
        'name': 'Badampudi',
        'short_name': 'Badampudi',
        'landmark': 'MDR0195, Badampudi, Unguturu',
        'village_town': 'Badampudi',
        'district': 'Eluru',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.828330'),
        'longitude': Decimal('81.474102'),
        'fee': Decimal('15000.00'),
    },
    {
        'code': 'VRGUDEM',
        'name': 'Venkata Ramannagudem',
        'short_name': 'VR Gudem',
        'landmark': 'Venkata Ramannagudem, Tadepalligudem',
        'village_town': 'Venkata Ramannagudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.877530'),
        'longitude': Decimal('81.470187'),
        'fee': Decimal('16500.00'),
    },
    {
        'code': 'KOMMUGUDEM',
        'name': 'Kommugudem',
        'short_name': 'Kommugudem',
        'landmark': 'Kommugudem, Tadepalligudem',
        'village_town': 'Kommugudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.916170'),
        'longitude': Decimal('81.530216'),
        'fee': Decimal('17500.00'),
    },
    {
        'code': 'PATTEMPALEM',
        'name': 'Pattempalem',
        'short_name': 'Pattempalem',
        'landmark': 'Pattempalem, Tadepalligudem',
        'village_town': 'Pattempalem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.930455'),
        'longitude': Decimal('81.534360'),
        'fee': Decimal('18500.00'),
    },
    {
        'code': 'TPG-CAMPUS',
        'name': 'College Campus (Tadepalligudem)',
        'short_name': 'College Campus',
        'landmark': 'Default destination reference from TransitConfig',
        'village_town': 'Tadepalligudem',
        'district': 'West Godavari',
        'state': 'Andhra Pradesh',
        'latitude': Decimal('16.814500'),
        'longitude': Decimal('81.526900'),
        'fee': Decimal('0.00'),
    },
]

# Candidates that could NOT be uniquely verified around Tadepalligudem in OSM Nominatim.
# Marked inactive and excluded from all routes until surveyed by Head of Bus Department.
UNVERIFIED_CANDIDATES = [
    ('SKD-STATUE', 'Sri Krishna Devarayulu Statue area', 'Tadepalligudem'),
    ('SVR-CIRCLE', 'S. V. Ranga Rao Statue Circle', 'Tadepalligudem'),
    ('VEERAMPALEM', 'Veerampalem', 'West Godavari'),
]

ROUTES_DEF = [
    {
        'code': 'R-NORTH',
        'name': 'Pattempalem — Kommugudem — Tadepalligudem Campus',
        'start': 'Pattempalem',
        'dest': 'College Campus (Tadepalligudem)',
        'color': '#0D5C63',
        'fee': Decimal('18500.00'),
        'stops': [
            ('PATTEMPALEM', 0, Decimal('0.00')),
            ('KOMMUGUDEM', 8, Decimal('1.80')),
            ('TPG-APSRTC', 30, Decimal('13.40')),
            ('TPG-CAMPUS', 38, Decimal('14.60')),
        ],
    },
    {
        'code': 'R-WEST',
        'name': 'Venkata Ramannagudem — Pedatadepalli — Campus',
        'start': 'Venkata Ramannagudem',
        'dest': 'College Campus (Tadepalligudem)',
        'color': '#765934',
        'fee': Decimal('16500.00'),
        'stops': [
            ('VRGUDEM', 0, Decimal('0.00')),
            ('PEDATADEPALLI', 14, Decimal('5.20')),
            ('TPG-APSRTC', 28, Decimal('9.80')),
            ('TPG-CAMPUS', 36, Decimal('11.00')),
        ],
    },
    {
        'code': 'R-SOUTH',
        'name': 'Pentapadu — Canal Stop — Railway Station — Campus',
        'start': 'Pentapadu Agraharam',
        'dest': 'College Campus (Tadepalligudem)',
        'color': '#1F6F50',
        'fee': Decimal('12000.00'),
        'stops': [
            ('PENTAPADU', 0, Decimal('0.00')),
            ('TPG-CANAL', 10, Decimal('2.80')),
            ('TPG-RLY', 16, Decimal('3.90')),
            ('TPG-CAMPUS', 22, Decimal('4.70')),
        ],
    },
    {
        'code': 'R-SW',
        'name': 'Badampudi — Padala — Railway Station — Campus',
        'start': 'Badampudi',
        'dest': 'College Campus (Tadepalligudem)',
        'color': '#8C3B2B',
        'fee': Decimal('15000.00'),
        'stops': [
            ('BADAMPUDI', 0, Decimal('0.00')),
            ('PADALA', 12, Decimal('4.40')),
            ('TPG-RLY', 22, Decimal('7.50')),
            ('TPG-CAMPUS', 28, Decimal('8.30')),
        ],
    },
]

DRIVERS_DEF = [
    ('drv_ramesh', 'Ramesh', 'Babu', '9000000101', 'DRV-T01', 'AP37-TEST-2019-001', 9, True),
    ('drv_suresh', 'Suresh', 'Naidu', '9000000102', 'DRV-T02', 'AP37-TEST-2020-002', 7, True),
    ('drv_venkat', 'Venkatesh', 'Rao', '9000000103', 'DRV-T03', 'AP37-TEST-2018-003', 11, True),
    ('drv_mahesh', 'Mahesh', 'Varma', '9000000104', 'DRV-T04', 'AP37-TEST-2021-004', 5, True),
    ('drv_prasad', 'Prasad', 'Reddy', '9000000105', 'DRV-T05', 'AP37-TEST-2017-005', 12, True),
    ('drv_kiran', 'Kiran', 'Kumar', '9000000106', 'DRV-T06', 'AP37-TEST-2022-006', 4, False),
]

# 16 synthetic students across ALL 6 payment statuses.
# Only PAID_VERIFIED students receive transport_student_id, transport_username & is_transport_active=True.
STUDENTS_DEF = [
    # (roll, first, last, dept, year, phone, email_prefix, pickup_code, route_code, pay_status, note)
    ('24B01A0501', 'Ananya', 'Test', 'CSE', 2, '9100000001', 'ananya.t01', 'PATTEMPALEM', 'R-NORTH', 'PAID_VERIFIED', 'Verified NEFT receipt'),
    ('24B01A0502', 'Karthik', 'Test', 'ECE', 3, '9100000002', 'karthik.t02', 'KOMMUGUDEM', 'R-NORTH', 'PAID_VERIFIED', 'Verified UPI receipt'),
    ('24B01A0503', 'Divya', 'Test', 'IT', 1, '9100000003', 'divya.t03', 'TPG-APSRTC', 'R-NORTH', 'PAID_VERIFIED', 'Verified counter receipt'),
    ('24B01A0504', 'Sai', 'Test', 'MECH', 4, '9100000004', 'sai.t04', 'VRGUDEM', 'R-WEST', 'PAID_VERIFIED', 'Verified NEFT receipt'),
    ('24B01A0505', 'Lakshmi', 'Test', 'CSE', 2, '9100000005', 'lakshmi.t05', 'PEDATADEPALLI', 'R-WEST', 'PAID_VERIFIED', 'Verified UPI receipt'),
    ('24B01A0506', 'Rohan', 'Test', 'EEE', 3, '9100000006', 'rohan.t06', 'PENTAPADU', 'R-SOUTH', 'PAID_VERIFIED', 'Verified bank challan'),
    ('24B01A0507', 'Sneha', 'Test', 'CSE', 1, '9100000007', 'sneha.t07', 'TPG-CANAL', 'R-SOUTH', 'PAID_VERIFIED', 'Verified UPI receipt'),
    ('24B01A0508', 'Arjun', 'Test', 'CIVIL', 4, '9100000008', 'arjun.t08', 'BADAMPUDI', 'R-SW', 'PAID_VERIFIED', 'Verified NEFT receipt'),
    ('24B01A0509', 'Kavya', 'Test', 'ECE', 2, '9100000009', 'kavya.t09', 'PADALA', 'R-SW', 'PAID_VERIFIED', 'Verified UPI receipt'),
    ('24B01A0510', 'Nikhil', 'Test', 'IT', 3, '9100000010', 'nikhil.t10', 'TPG-RLY', 'R-SOUTH', 'PAID_VERIFIED', 'Verified counter receipt'),
    # Non-activated students (NO transport_student_id / NO transport_username / cannot reserve seats)
    ('24B01A0511', 'Bhavana', 'Test', 'CSE', 1, '9100000011', 'bhavana.t11', 'PATTEMPALEM', 'R-NORTH', 'PENDING', 'Fee invoice generated; unpaid'),
    ('24B01A0512', 'Harsha', 'Test', 'ECE', 2, '9100000012', 'harsha.t12', 'VRGUDEM', 'R-WEST', 'PENDING', 'Fee invoice generated; unpaid'),
    ('24B01A0513', 'Meghana', 'Test', 'IT', 2, '9100000013', 'meghana.t13', 'PENTAPADU', 'R-SOUTH', 'PAYMENT_SUBMITTED', 'UPI reference submitted; awaiting desk check'),
    ('24B01A0514', 'Pranav', 'Test', 'MECH', 3, '9100000014', 'pranav.t14', 'BADAMPUDI', 'R-SW', 'VERIFICATION_PENDING', 'Bank challan queued for Head approval'),
    ('24B01A0515', 'Swathi', 'Test', 'EEE', 1, '9100000015', 'swathi.t15', 'PEDATADEPALLI', 'R-WEST', 'REJECTED', 'Receipt amount mismatch (shortfall INR 1,500)'),
    ('24B01A0516', 'Tarun', 'Test', 'CIVIL', 2, '9100000016', 'tarun.t16', 'PADALA', 'R-SW', 'FAILED', 'Payment gateway timeout'),
]


class Command(BaseCommand):
    help = 'Seed interconnected Tadepalligudem synthetic test data (idempotent). Use --reset to clear test records only.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Remove only clearly marked synthetic test records before re-seeding.',
        )
        parser.add_argument(
            '--include-demo-admin',
            action='store_true',
            help='Also create/update the synthetic hod_test superuser (enabled automatically when DEBUG=True).',
        )

    def _clear_test_data(self):
        test_users = User.objects.filter(email__iendswith=f'@{TEST_DOMAIN}')
        test_bus_nums = list(range(1, 9))
        SeatReservation.objects.filter(student__user__in=test_users).delete()
        StudentJourney.objects.filter(student__user__in=test_users).delete()
        TransportPayment.objects.filter(student__user__in=test_users).delete()
        BusLocation.objects.filter(bus__bus_number__in=test_bus_nums, bus__registration_number__startswith='AP-37-T-').delete()
        Trip.objects.filter(bus__bus_number__in=test_bus_nums, bus__registration_number__startswith='AP-37-T-').delete()
        Bus.objects.filter(bus_number__in=test_bus_nums, registration_number__startswith='AP-37-T-').delete()
        TransportFee.objects.filter(academic_year=ACADEMIC_YEAR, stop__code__in=[s['code'] for s in VERIFIED_STOPS]).delete()
        Route.objects.filter(route_code__in=[r['code'] for r in ROUTES_DEF]).delete()
        BusStop.objects.filter(
            code__in=[s['code'] for s in VERIFIED_STOPS] + [u[0] for u in UNVERIFIED_CANDIDATES]
        ).delete()
        test_users.delete()

    @transaction.atomic
    def handle(self, *args, **options):
        if options['reset']:
            self._clear_test_data()
            self.stdout.write(self.style.WARNING('Cleared existing synthetic test records.'))

        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        yesterday = today - timedelta(days=1)
        now = timezone.now()

        # 0. Campus regional configuration (Tadepalligudem)
        TransitConfig.get_solo()

        # 1. Head of Bus Department: preserve any real admin account; never create a weak-password
        # superuser in production unless --include-demo-admin is explicitly passed.
        from django.conf import settings
        create_demo_admin = settings.DEBUG or options.get('include_demo_admin', False)
        if create_demo_admin:
            hod_user, _ = User.objects.get_or_create(
                username='hod_test',
                defaults={
                    'email': f'hod.test@{TEST_DOMAIN}',
                    'first_name': 'Head',
                    'last_name': 'TransportDept (Test)',
                    'phone': '9000000001',
                    'role': User.Role.ADMIN,
                    'is_staff': True,
                    'is_superuser': True,
                    'is_active': True,
                },
            )
            hod_user.set_password('HodTest@2026')
            hod_user.save()
            DepartmentHeadProfile.objects.get_or_create(
                user=hod_user,
                defaults={'employee_id': 'HOD-TEST-001', 'department': 'Bus Transportation Department'},
            )
            admin_label = '1 demo Head'
        else:
            # Read-only reference to existing real Head account (never modified or deleted).
            hod_user = User.objects.filter(role=User.Role.ADMIN, is_active=True).order_by('id').first()
            admin_label = '0 demo Head (real admin preserved)'

        # 2. Stops (verified real OSM coordinates + unverified inactive candidates)
        stops = {}
        for sd in VERIFIED_STOPS:
            stop, _ = BusStop.objects.update_or_create(
                code=sd['code'],
                defaults={
                    'name': sd['name'],
                    'short_name': sd['short_name'],
                    'landmark': sd['landmark'],
                    'village_town': sd['village_town'],
                    'district': sd['district'],
                    'state': sd['state'],
                    'latitude': sd['latitude'],
                    'longitude': sd['longitude'],
                    'is_verified': True,
                    'is_active': True,
                },
            )
            stops[sd['code']] = stop
        campus_stop = stops['TPG-CAMPUS']

        for ucode, uname, uarea in UNVERIFIED_CANDIDATES:
            BusStop.objects.update_or_create(
                code=ucode,
                defaults={
                    'name': uname,
                    'short_name': uname[:24],
                    'landmark': 'UNVERIFIED — exact boarding point not yet confirmed in OSM',
                    'village_town': uarea,
                    'district': 'West Godavari',
                    'state': 'Andhra Pradesh',
                    'latitude': Decimal('0.000000'),
                    'longitude': Decimal('0.000000'),
                    'is_verified': False,
                    'is_active': False,
                },
            )

        # 3. Routes with shared common Tadepalligudem stops & ordered distances
        routes = {}
        for rd in ROUTES_DEF:
            route, _ = Route.objects.update_or_create(
                route_code=rd['code'],
                defaults={
                    'name': rd['name'],
                    'start_location': rd['start'],
                    'destination': rd['dest'],
                    'color_hex': rd['color'],
                    'annual_transport_fee': rd['fee'],
                    'is_active': True,
                },
            )
            for idx, (scode, offset_min, dist_km) in enumerate(rd['stops'], start=1):
                RouteStop.objects.update_or_create(
                    route=route,
                    stop=stops[scode],
                    defaults={
                        'sequence_order': idx,
                        'scheduled_offset_minutes': offset_min,
                        'distance_from_start_km': dist_km,
                    },
                )
            routes[rd['code']] = route

        # 4. Location-based configurable TransportFee records (TEST DATA ONLY)
        fee_map = {}
        for sd in VERIFIED_STOPS:
            if sd['code'] == 'TPG-CAMPUS':
                continue
            route_ref = next(
                (routes[rd['code']] for rd in ROUTES_DEF if any(sc == sd['code'] for sc, _, _ in rd['stops'])),
                None,
            )
            fee_obj, _ = TransportFee.objects.update_or_create(
                academic_year=ACADEMIC_YEAR,
                stop=stops[sd['code']],
                defaults={
                    'route': route_ref,
                    'amount': sd['fee'],
                    'is_active': True,
                    'notes': 'TEST DATA ONLY — editable by Head of Bus Department.',
                },
            )
            fee_map[sd['code']] = fee_obj

        # 5. Drivers (6 synthetic accounts; 1 inactive)
        drivers = {}
        for uname, fname, lname, phone, empid, lic, exp, is_active in DRIVERS_DEF:
            du, _ = User.objects.get_or_create(
                username=uname,
                defaults={
                    'email': f'{uname}@{TEST_DOMAIN}',
                    'first_name': fname,
                    'last_name': lname,
                    'phone': phone,
                    'role': User.Role.DRIVER,
                    'is_active': is_active,
                },
            )
            du.phone = phone
            du.is_active = is_active
            du.set_password('DriverTest@2026')
            du.save()
            dp, _ = DriverProfile.objects.update_or_create(
                employee_id=empid,
                defaults={
                    'user': du,
                    'license_number': lic,
                    'experience_years': exp,
                    'is_available': is_active,
                },
            )
            drivers[uname] = dp

        # 6. Buses (8 buses covering all required capacities & operational states)
        buses_spec = [
            # (num, reg, cap, route, driver_key, area, status, delay_min, note, is_active)
            (1, 'AP-37-T-1001', 40, 'R-NORTH', 'drv_ramesh', 'Pattempalem — Kommugudem', Bus.Status.ON_TIME, 0, 'Running (DEMO GPS)', True),
            (2, 'AP-37-T-1002', 35, 'R-WEST', 'drv_suresh', 'Venkata Ramannagudem — Pedatadepalli', Bus.Status.FULL, 0, 'All seats reserved/occupied', True),
            (3, 'AP-37-T-1003', 45, 'R-SOUTH', 'drv_venkat', 'Pentapadu — Canal Stop', Bus.Status.ARRIVING, 0, 'Boarding at stop', True),
            (4, 'AP-37-T-1004', 50, 'R-SW', 'drv_mahesh', 'Badampudi — Padala', Bus.Status.ON_TIME, 0, 'Scheduled upcoming', True),
            (5, 'AP-37-T-1005', 30, 'R-NORTH', 'drv_prasad', 'Kommugudem — APSRTC', Bus.Status.DELAYED, 10, 'Partially booked (10m delay)', True),
            (6, 'AP-37-T-1006', 40, 'R-SOUTH', None, 'Pentapadu — Railway Station', Bus.Status.OFFLINE, 0, 'Temporarily unavailable / No driver', True),
            (7, 'AP-37-T-1007', 35, 'R-WEST', None, 'Pedatadepalli — APSRTC', Bus.Status.MAINTENANCE, 0, 'Under maintenance', False),
            (8, 'AP-37-T-1008', 45, 'R-SW', None, 'Padala — Railway Station', Bus.Status.ON_TIME, 0, 'Fully available / standby', True),
        ]
        buses = {}
        for num, reg, cap, rcode, dkey, area, bstatus, delay, note, active in buses_spec:
            bus, _ = Bus.objects.update_or_create(
                bus_number=num,
                defaults={
                    'bus_code': f'Bus {num}',
                    'registration_number': reg,
                    'name': f'Bus {num}',
                    'assigned_area': area,
                    'total_capacity': cap,
                    'assigned_route': routes[rcode],
                    'assigned_driver': drivers[dkey] if dkey else None,
                    'status': bstatus,
                    'delay_minutes': delay,
                    'status_note': note,
                    'is_active': active,
                },
            )
            bus.generate_seats()
            buses[num] = bus

        # 7. Students (16 synthetic records across all 6 payment statuses)
        students = {}
        active_students = []
        for idx, (roll, fname, lname, dept, year, phone, eprefix, pcode, rcode, pstatus, pnote) in enumerate(STUDENTS_DEF, start=1):
            is_verified = (pstatus == 'PAID_VERIFIED')
            trn_id = f'TRN-2026-{idx:03d}' if is_verified else None
            trn_username = f'trn_s{idx:02d}' if is_verified else None
            login_username = trn_username if is_verified else f'pending_{roll.lower()}'
            tstatus_map = {
                'PAID_VERIFIED': StudentProfile.TransportStatus.ACTIVE,
                'PENDING': StudentProfile.TransportStatus.PENDING_PAYMENT,
                'PAYMENT_SUBMITTED': StudentProfile.TransportStatus.PAYMENT_SUBMITTED,
                'VERIFICATION_PENDING': StudentProfile.TransportStatus.VERIFICATION_PENDING,
                'REJECTED': StudentProfile.TransportStatus.REJECTED,
                'FAILED': StudentProfile.TransportStatus.FAILED,
            }
            su, _ = User.objects.get_or_create(
                email=f'{eprefix}@{TEST_DOMAIN}',
                defaults={
                    'username': login_username,
                    'first_name': fname,
                    'last_name': lname,
                    'phone': phone,
                    'role': User.Role.STUDENT,
                    'is_active': True,
                },
            )
            su.username = login_username
            su.first_name = fname
            su.last_name = lname
            su.phone = phone
            su.set_password('StudentTest@2026')
            su.save()

            sp, _ = StudentProfile.objects.update_or_create(
                student_id=roll,
                defaults={
                    'user': su,
                    'transport_student_id': trn_id,
                    'transport_username': trn_username,
                    'transport_status': tstatus_map[pstatus],
                    'is_transport_active': is_verified,
                    'department': dept,
                    'year_of_study': year,
                    'default_pickup_stop': stops[pcode],
                    'default_destination_stop': campus_stop,
                    'assigned_route': routes[rcode] if is_verified else None,
                },
            )
            students[roll] = sp
            if is_verified:
                active_students.append(sp)

            fee_cfg = fee_map[pcode]
            TransportPayment.objects.update_or_create(
                payment_ref=f'PAY-TEST-2026-{idx:03d}',
                defaults={
                    'student': sp,
                    'pickup_stop': stops[pcode],
                    'route': routes[rcode],
                    'fee_config': fee_cfg,
                    'academic_year': ACADEMIC_YEAR,
                    'amount': fee_cfg.amount,
                    'status': pstatus,
                    'submitted_at': None if pstatus == 'PENDING' else now - timedelta(days=max(1, 12 - idx)),
                    'verified_by': hod_user if is_verified or pstatus == 'REJECTED' else None,
                    'verified_at': now - timedelta(days=max(1, 10 - idx)) if is_verified or pstatus == 'REJECTED' else None,
                    'notes': pnote,
                },
            )

        # 8. Trips (11 idempotent trips; never deletes existing real trips)
        trips = {}
        trips_spec = [
            ('t_b1_live', 1, 'R-NORTH', 'drv_ramesh', today, Trip.Shift.MORNING, time(7, 30), time(8, 15), Trip.Status.ACTIVE, True, 'Running (DEMO GPS)'),
            ('t_b2_live', 2, 'R-WEST', 'drv_suresh', today, Trip.Shift.MORNING, time(7, 35), time(8, 20), Trip.Status.ACTIVE, True, 'Stopped at Pedatadepalli (DEMO)'),
            ('t_b3_board', 3, 'R-SOUTH', 'drv_venkat', today, Trip.Shift.MORNING, time(7, 50), time(8, 25), Trip.Status.BOARDING, True, 'Boarding near Canal Stop (DEMO)'),
            ('t_b4_sched', 4, 'R-SW', 'drv_mahesh', today, Trip.Shift.MORNING, time(8, 15), time(8, 50), Trip.Status.SCHEDULED, True, 'Stale GPS demo'),
            ('t_b5_delay', 5, 'R-NORTH', 'drv_prasad', today, Trip.Shift.AFTERNOON, time(13, 30), time(14, 15), Trip.Status.DELAYED, True, 'Disconnected GPS demo (10m delay)'),
            ('t_b8_open', 8, 'R-SW', None, today, Trip.Shift.EVENING, time(17, 15), time(17, 55), Trip.Status.SCHEDULED, False, 'Fully available evening standby'),
            ('t_b7_canc', 7, 'R-WEST', None, today, Trip.Shift.MORNING, time(7, 45), time(8, 30), Trip.Status.CANCELLED, False, 'Cancelled — bus under maintenance'),
            ('t_b1_prev', 1, 'R-NORTH', 'drv_ramesh', yesterday, Trip.Shift.MORNING, time(7, 30), time(8, 15), Trip.Status.COMPLETED, True, 'Completed yesterday'),
            ('t_b3_prev', 3, 'R-SOUTH', 'drv_venkat', yesterday, Trip.Shift.MORNING, time(7, 50), time(8, 25), Trip.Status.COMPLETED, True, 'Completed yesterday'),
            ('t_b1_next', 1, 'R-NORTH', 'drv_ramesh', tomorrow, Trip.Shift.MORNING, time(7, 30), time(8, 15), Trip.Status.SCHEDULED, False, 'Upcoming tomorrow'),
            ('t_b2_next', 2, 'R-WEST', 'drv_suresh', tomorrow, Trip.Shift.MORNING, time(7, 35), time(8, 20), Trip.Status.SCHEDULED, False, 'Upcoming tomorrow'),
        ]
        for key, bnum, rcode, dkey, jdate, shift, tstart, tend, tstatus, issim, notes in trips_spec:
            trips[key], _ = Trip.objects.update_or_create(
                bus=buses[bnum],
                route=routes[rcode],
                journey_date=jdate,
                scheduled_start=tstart,
                defaults={
                    'driver': drivers[dkey] if dkey else None,
                    'shift': shift,
                    'scheduled_end': tend,
                    'actual_start': (now - timedelta(minutes=25)) if tstatus in (Trip.Status.ACTIVE, Trip.Status.BOARDING, Trip.Status.DELAYED) else (now - timedelta(days=1)) if tstatus == Trip.Status.COMPLETED else None,
                    'actual_end': (now - timedelta(days=1) + timedelta(minutes=40)) if tstatus == Trip.Status.COMPLETED else None,
                    'status': tstatus,
                    'delay_minutes': 10 if tstatus == Trip.Status.DELAYED else 0,
                    'is_simulation': issim,
                    'notes': notes,
                },
            )

        # 9. Seat Occupancy + Individual Seat Floor Plans + 28 Interconnected DEMO Reservations
        # Strictly delete ONLY synthetic demo-student reservations (never real student bookings!).
        SeatReservation.objects.filter(student__user__email__iendswith=f'@{TEST_DOMAIN}').delete()

        # Target (occupied_count, reserved_count) matching exact examples & scenarios
        occ_targets = {
            1: (8, 12),   # 40 cap -> 20 avail
            2: (5, 30),   # 35 cap -> 0 avail (FULL)
            3: (15, 10),  # 45 cap -> 20 avail
            4: (0, 8),    # 50 cap -> 42 avail
            5: (10, 12),  # 30 cap -> 8 avail
            6: (0, 0),    # 40 cap -> 40 avail (OFFLINE, unbookable)
            7: (0, 0),    # 35 cap -> 35 avail (MAINTENANCE, unbookable)
            8: (0, 0),    # 45 cap -> 45 avail (fully available)
        }
        for bnum, (occ_cnt, res_cnt) in occ_targets.items():
            bus = buses[bnum]
            has_real_bookings = SeatReservation.objects.filter(
                bus=bus,
                status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
            ).exclude(student__user__email__iendswith=f'@{TEST_DOMAIN}').exists()
            if has_real_bookings:
                continue  # Preserve seat floor plan & counts if real students have booked on this bus.
            seats_qs = list(bus.seats.order_by('row_number', 'col_label'))
            for i, s in enumerate(seats_qs):
                if i < occ_cnt:
                    st = Seat.SeatStatus.OCCUPIED
                elif i < occ_cnt + res_cnt:
                    st = Seat.SeatStatus.RESERVED
                else:
                    st = Seat.SeatStatus.AVAILABLE
                s.status = st
                s.save(update_fields=['status', 'updated_at'])
            SeatOccupancy.objects.update_or_create(
                bus=bus,
                defaults={
                    'total_seats': bus.total_capacity,
                    'occupied_seats': occ_cnt,
                    'reserved_seats': res_cnt,
                    'source': SeatOccupancy.Source.ADMIN,
                    'updated_by': hod_user,
                },
            )

        # Create 28 reservation records across active students ONLY (CONFIRMED, PENDING, CANCELLED, COMPLETED)
        # Active bookings use seats inside each bus's RESERVED band so counts remain strictly consistent.
        res_created = 0
        def _book(bus_num, seat_idx, student, trip, jdate, status_val, note):
            nonlocal res_created
            bus = buses[bus_num]
            seat = list(bus.seats.order_by('row_number', 'col_label'))[seat_idx]
            if status_val in (SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED):
                if SeatReservation.objects.filter(
                    bus=bus, seat=seat, journey_date=jdate,
                    status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
                ).exists():
                    return  # Preserve any existing active (e.g. real student) reservation.
            res = SeatReservation.objects.create(
                student=student,
                bus=bus,
                route=bus.assigned_route,
                trip=trip,
                seat=seat,
                pickup_stop=student.default_pickup_stop,
                destination_stop=campus_stop,
                journey_date=jdate,
                status=status_val,
                cancelled_at=now if status_val == SeatReservation.Status.CANCELLED else None,
            )
            BookingHistory.objects.create(reservation=res, action=BookingHistory.Action.CREATED, actor=student.user, note=note)
            if status_val == SeatReservation.Status.CONFIRMED:
                BookingHistory.objects.create(reservation=res, action=BookingHistory.Action.CONFIRMED, actor=student.user, note='Confirmed booking.')
            elif status_val == SeatReservation.Status.CANCELLED:
                BookingHistory.objects.create(reservation=res, action=BookingHistory.Action.CANCELLED, actor=student.user, note='Cancelled — seat released.')
            elif status_val == SeatReservation.Status.COMPLETED:
                BookingHistory.objects.create(reservation=res, action=BookingHistory.Action.COMPLETED, actor=hod_user, note='Trip completed.')
            res_created += 1

        # Today CONFIRMED / PENDING reservations
        for i in range(6):
            _book(1, 8 + i, active_students[i % 3], trips['t_b1_live'], today, SeatReservation.Status.CONFIRMED, 'Bus 1 live morning trip')
        for i in range(4):
            _book(2, 5 + i, active_students[3 + (i % 2)], trips['t_b2_live'], today, SeatReservation.Status.CONFIRMED, 'Bus 2 full morning trip')
        for i in range(4):
            _book(3, 15 + i, active_students[5 + (i % 2)], trips['t_b3_board'], today, SeatReservation.Status.CONFIRMED, 'Bus 3 boarding trip')
        for i in range(3):
            _book(4, i, active_students[7 + (i % 2)], trips['t_b4_sched'], today, SeatReservation.Status.CONFIRMED, 'Bus 4 upcoming morning trip')
        for i in range(2):
            _book(5, 10 + i, active_students[i % 3], trips['t_b5_delay'], today, SeatReservation.Status.PENDING, 'Pending seat lock on Bus 5')

        # Tomorrow CONFIRMED upcoming reservations (proves per-date isolation)
        _book(1, 20, active_students[0], trips['t_b1_next'], tomorrow, SeatReservation.Status.CONFIRMED, 'Tomorrow Bus 1 booking')
        _book(1, 21, active_students[1], trips['t_b1_next'], tomorrow, SeatReservation.Status.CONFIRMED, 'Tomorrow Bus 1 booking')
        _book(2, 10, active_students[3], trips['t_b2_next'], tomorrow, SeatReservation.Status.CONFIRMED, 'Tomorrow Bus 2 booking')

        # CANCELLED bookings (on AVAILABLE seats so released seats are truly free!)
        _book(1, 35, active_students[2], trips['t_b1_live'], today, SeatReservation.Status.CANCELLED, 'Cancelled by student')
        _book(3, 40, active_students[6], trips['t_b3_board'], today, SeatReservation.Status.CANCELLED, 'Cancelled by student')
        _book(4, 45, active_students[8], trips['t_b4_sched'], today, SeatReservation.Status.CANCELLED, 'Cancelled by student')

        # COMPLETED bookings (yesterday)
        _book(1, 30, active_students[0], trips['t_b1_prev'], yesterday, SeatReservation.Status.COMPLETED, 'Completed yesterday')
        _book(1, 31, active_students[1], trips['t_b1_prev'], yesterday, SeatReservation.Status.COMPLETED, 'Completed yesterday')
        _book(3, 35, active_students[5], trips['t_b3_prev'], yesterday, SeatReservation.Status.COMPLETED, 'Completed yesterday')

        # 10. DEMO GPS Locations (strictly replace simulated rows only; never touch real GPS pings)
        BusLocation.objects.filter(
            bus__in=buses.values(),
            is_simulated=True,
            source=BusLocation.Source.SIMULATION,
        ).delete()
        demo_gps = [
            # (bus_num, trip_key, lat, lng, speed, accuracy, age_seconds, desc)
            (1, 't_b1_live', Decimal('16.866000'), Decimal('81.526000'), Decimal('28.0'), Decimal('8.5'), 5, 'Moving along R-NORTH (DEMO)'),
            (2, 't_b2_live', Decimal('16.844188'), Decimal('81.495394'), Decimal('0.0'), Decimal('6.0'), 10, 'Stopped at Pedatadepalli (DEMO)'),
            (3, 't_b3_board', Decimal('16.807281'), Decimal('81.532108'), Decimal('18.5'), Decimal('10.0'), 8, 'Approaching Railway Station (DEMO)'),
            (4, 't_b4_sched', Decimal('16.816000'), Decimal('81.488000'), Decimal('12.0'), Decimal('20.0'), 75, 'Stale GPS (DEMO)'),
            (5, 't_b5_delay', Decimal('16.905000'), Decimal('81.529000'), Decimal('0.0'), Decimal('35.0'), 600, 'Disconnected/Offline GPS (DEMO)'),
        ]
        for bnum, tkey, lat, lng, speed, acc, age_s, _ in demo_gps:
            BusLocation.objects.create(
                bus=buses[bnum],
                trip=trips[tkey],
                latitude=lat,
                longitude=lng,
                speed_kmh=speed,
                accuracy_m=acc,
                source=BusLocation.Source.SIMULATION,
                is_simulated=True,
                recorded_at=now - timedelta(seconds=age_s),
            )

        self.stdout.write(self.style.SUCCESS(
            f'Seeded: {admin_label}, {len(DRIVERS_DEF)} Drivers, {len(STUDENTS_DEF)} Students '
            f'({len(active_students)} active / {len(STUDENTS_DEF)-len(active_students)} inactive), '
            f'{len(VERIFIED_STOPS)} Verified Stops (+{len(UNVERIFIED_CANDIDATES)} unverified inactive), '
            f'{len(ROUTES_DEF)} Routes, {len(buses_spec)} Buses, {len(trips_spec)} Trips, '
            f'{res_created} Reservations, {len(demo_gps)} DEMO GPS pings.'
        ))
