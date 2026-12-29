"""Idempotent development seed data for CampusTransit (Tadepalligudem, West Godavari, AP).

IMPORTANT: No village names, pickup points, roads, or GPS coordinates are fabricated.
Administrators configure real village/town pickup stops and routes via Admin -> Routes & Bus Stops.
"""
from datetime import time
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import DepartmentHeadProfile, DriverProfile, StudentProfile, User
from buses.models import Bus, Seat
from routes.models import Route, TransitConfig
from seats.models import SeatOccupancy
from trips.models import Trip


class Command(BaseCommand):
    help = 'Seed development accounts, fleet buses, drivers, and regional config (no fake village stops).'

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write('Seeding CampusTransit development accounts & fleet...')

        # 0. Regional College Destination config (editable in Admin -> Settings)
        TransitConfig.get_solo()

        # 1. Admin User
        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@campustransit.edu',
                'first_name': 'Rohan',
                'last_name': 'Kulkarni',
                'role': User.Role.ADMIN,
                'phone': '+91 98450 00100',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin_user.set_password('admin123')
            admin_user.save()
        DepartmentHeadProfile.objects.get_or_create(
            user=admin_user,
            defaults={'employee_id': 'HOD-BUS-001'},
        )

        # 2. Sample placeholder routes (admin adds actual village stops & coordinates in UI)
        route_specs = [
            ('Route 4A', 'Corridor A — Add Village Stops in Admin', 'Origin A', 'College Campus', '#0D5C63'),
            ('Route 2B', 'Corridor B — Add Village Stops in Admin', 'Origin B', 'College Campus', '#006D3D'),
            ('Route 1C', 'Corridor C — Add Village Stops in Admin', 'Origin C', 'College Campus', '#765934'),
        ]
        routes = {}
        for code, name, start_loc, dest, color in route_specs:
            route, _ = Route.objects.get_or_create(
                route_code=code,
                defaults={
                    'name': name,
                    'start_location': start_loc,
                    'destination': dest,
                    'color_hex': color,
                    'is_active': True,
                },
            )
            routes[code] = route

        # 3. Student Users
        student_specs = [
            ('student', 'Aarav', 'Mehta', 'aarav.mehta@campustransit.edu', 'STU-2026-0418', 'Computer Science', 3),
            ('priya', 'Priya', 'Sharma', 'priya.sharma@campustransit.edu', 'STU-2026-0422', 'Electronics', 2),
            ('karthik', 'Karthik', 'Rao', 'karthik.rao@campustransit.edu', 'STU-2026-0435', 'Mechanical', 4),
            ('ananya', 'Ananya', 'Verma', 'ananya.verma@campustransit.edu', 'STU-2026-0441', 'Information Science', 1),
        ]
        for uname, fname, lname, email, sid, dept, year in student_specs:
            u, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    'first_name': fname,
                    'last_name': lname,
                    'email': email,
                    'role': User.Role.STUDENT,
                    'phone': '+91 98451 11223',
                },
            )
            if created:
                u.set_password('student123')
                u.save()
            StudentProfile.objects.get_or_create(
                user=u,
                defaults={
                    'student_id': sid,
                    'department': dept,
                    'year_of_study': year,
                },
            )

        # 4. Drivers
        driver_specs = [
            ('driver', 'Rajesh', 'Kumar', 'DRV-101', 'AP37-DL-2019-4411', 8),
            ('vikram', 'Vikram', 'Singh', 'DRV-102', 'AP37-DL-2018-7822', 9),
            ('suresh', 'Suresh', 'Nair', 'DRV-103', 'AP37-DL-2020-3109', 6),
            ('manoj', 'Manoj', 'Patel', 'DRV-104', 'AP37-DL-2017-5540', 11),
            ('deepak', 'Deepak', 'Verma', 'DRV-105', 'AP37-DL-2021-6612', 4),
            ('arun', 'Arun', 'Gowda', 'DRV-106', 'AP37-DL-2019-9041', 7),
            ('ramesh', 'Ramesh', 'Babu', 'DRV-107', 'AP37-DL-2016-2205', 12),
            ('girish', 'Girish', 'Kamble', 'DRV-108', 'AP37-DL-2020-8733', 5),
        ]
        drivers = {}
        for uname, fname, lname, emp_id, lic, exp in driver_specs:
            u, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    'first_name': fname,
                    'last_name': lname,
                    'email': f'{uname}@campustransit.edu',
                    'role': User.Role.DRIVER,
                    'phone': '+91 98452 33445',
                },
            )
            if created:
                u.set_password('driver123')
                u.save()
            dp, _ = DriverProfile.objects.get_or_create(
                user=u,
                defaults={
                    'employee_id': emp_id,
                    'license_number': lic,
                    'experience_years': exp,
                    'is_available': True,
                },
            )
            drivers[emp_id] = dp

        # 5. Fleet Buses (no fabricated GPS pings — locations come from real driver GPS or explicit simulation)
        bus_specs = [
            ('CB-104', 'AP-37-T-4821', 'Bus CB-104', 45, 25, 6, 'Route 4A', 'DRV-101', Bus.Status.ON_TIME, 0),
            ('CB-112', 'AP-37-T-6330', 'Bus CB-112', 40, 30, 5, 'Route 4A', 'DRV-102', Bus.Status.ARRIVING, 0),
            ('CB-108', 'AP-37-T-5109', 'Bus CB-108', 45, 18, 5, 'Route 4A', 'DRV-103', Bus.Status.ON_TIME, 0),
            ('CB-119', 'AP-37-T-7214', 'Bus CB-119', 45, 40, 5, 'Route 4A', 'DRV-104', Bus.Status.FULL, 0),
            ('CB-125', 'AP-37-T-8042', 'Bus CB-125', 45, 22, 4, 'Route 4A', 'DRV-105', Bus.Status.DELAYED, 5),
            ('CB-201', 'AP-37-T-3318', 'Bus CB-201', 45, 24, 5, 'Route 2B', 'DRV-106', Bus.Status.ON_TIME, 0),
            ('CB-204', 'AP-37-T-3392', 'Bus CB-204', 45, 26, 4, 'Route 2B', 'DRV-107', Bus.Status.ON_TIME, 0),
            ('CB-301', 'AP-37-T-9104', 'Bus CB-301', 45, 39, 4, 'Route 1C', 'DRV-108', Bus.Status.ON_TIME, 0),
        ]
        for code, reg, name, cap, occ, res, rcode, drv_id, status_val, delay in bus_specs:
            bus, _ = Bus.objects.get_or_create(
                bus_code=code,
                defaults={
                    'registration_number': reg,
                    'name': name,
                    'total_capacity': cap,
                    'assigned_route': routes[rcode],
                    'assigned_driver': drivers[drv_id],
                    'status': status_val,
                    'delay_minutes': delay,
                    'is_active': True,
                },
            )
            bus.generate_seats()
            SeatOccupancy.objects.get_or_create(
                bus=bus,
                defaults={
                    'total_seats': cap,
                    'occupied_seats': occ,
                    'reserved_seats': res,
                    'source': SeatOccupancy.Source.ADMIN,
                    'updated_by': admin_user,
                },
            )
            seats = list(bus.seats.order_by('row_number', 'col_label'))
            for idx, seat in enumerate(seats):
                if idx < occ:
                    seat.status = Seat.SeatStatus.OCCUPIED
                elif idx < occ + res:
                    seat.status = Seat.SeatStatus.RESERVED
                else:
                    seat.status = Seat.SeatStatus.AVAILABLE
            Seat.objects.bulk_update(seats, ['status'])
            Trip.objects.get_or_create(
                bus=bus,
                shift=Trip.Shift.MORNING,
                defaults={
                    'route': routes[rcode],
                    'driver': drivers[drv_id],
                    'scheduled_start': time(8, 0),
                    'scheduled_end': time(8, 45),
                    'status': Trip.Status.SCHEDULED,
                    'delay_minutes': delay,
                    'is_simulation': False,
                },
            )

        self.stdout.write(self.style.SUCCESS(
            'Seeded accounts & fleet cleanly (centered on Tadepalligudem, West Godavari, AP).\n'
            'Configure real village/town pickup stops via Admin -> Routes & Bus Stops.\n'
            '  Demo Admin:   admin / admin123\n'
            '  Demo Student: student / student123\n'
            '  Demo Driver:  driver / driver123'
        ))
