"""Automated test suite for CampusTransit core workflows, RBAC, concurrency, and pages."""
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import DriverProfile, StudentProfile, User
from buses.models import Bus
from routes.models import BusStop, Route, RouteStop
from seats.models import SeatOccupancy
from seats.services import reserve_individual_seat, update_bus_occupancy
from tracking.models import BusLocation
from tracking.services import build_bus_comparison, record_bus_location


class CampusTransitCoreTests(TestCase):
    def setUp(self):
        # Stops
        self.ng = BusStop.objects.create(code='NG', name='North Gate Stop', short_name='North Gate', latitude=12.9784, longitude=77.5912)
        self.eb = BusStop.objects.create(code='EB', name='Engineering Block', short_name='Engg. Block', latitude=12.9762, longitude=77.5978)
        self.ml = BusStop.objects.create(code='ML', name='Main Campus Library', short_name='Main Library', latitude=12.9718, longitude=77.6095)

        # Route 4A
        self.route = Route.objects.create(route_code='Route 4A', name='North Gate — Main Campus', start_location='North Gate', destination='Main Campus')
        RouteStop.objects.create(route=self.route, stop=self.ng, sequence_order=1, scheduled_offset_minutes=0, distance_from_start_km=0)
        RouteStop.objects.create(route=self.route, stop=self.eb, sequence_order=2, scheduled_offset_minutes=4, distance_from_start_km=0.9)
        RouteStop.objects.create(route=self.route, stop=self.ml, sequence_order=3, scheduled_offset_minutes=12, distance_from_start_km=2.7)

        # Users
        self.admin_user = User.objects.create_superuser('admin_t', 'a@t.edu', 'pass1234', role=User.Role.ADMIN)
        self.student_user = User.objects.create_user('student_t', 's@t.edu', 'pass1234', role=User.Role.STUDENT, first_name='Aarav', last_name='Mehta')
        self.student_profile = StudentProfile.objects.create(
            user=self.student_user,
            student_id='STU-001',
            transport_student_id='TRN-TEST-001',
            transport_username='trn_student_t',
            transport_status=StudentProfile.TransportStatus.ACTIVE,
            is_transport_active=True,
            assigned_route=self.route,
            default_pickup_stop=self.ng,
            default_destination_stop=self.ml,
        )

        self.driver1_user = User.objects.create_user('drv1', 'd1@t.edu', 'pass1234', role=User.Role.DRIVER, first_name='Rajesh', last_name='Kumar', phone='9876500001')
        self.driver1 = DriverProfile.objects.create(user=self.driver1_user, employee_id='DRV-1', license_number='LIC-1')

        self.driver2_user = User.objects.create_user('drv2', 'd2@t.edu', 'pass1234', role=User.Role.DRIVER, first_name='Vikram', last_name='Singh', phone='9876500002')
        self.driver2 = DriverProfile.objects.create(user=self.driver2_user, employee_id='DRV-2', license_number='LIC-2')

        # Buses
        self.bus1 = Bus.objects.create(bus_code='CB-104', registration_number='KA-01-1', name='Bus CB-104', total_capacity=45, assigned_route=self.route, assigned_driver=self.driver1, status=Bus.Status.ON_TIME)
        self.bus1.generate_seats()
        update_bus_occupancy(self.bus1, occupied_seats=25, reserved_seats=6, user=self.admin_user, source=SeatOccupancy.Source.ADMIN)
        record_bus_location(self.bus1, latitude=12.9760, longitude=77.6002, speed_kmh=20, is_simulated=True, source=BusLocation.Source.SIMULATION)

        self.bus2 = Bus.objects.create(bus_code='CB-112', registration_number='KA-01-2', name='Bus CB-112', total_capacity=40, assigned_route=self.route, assigned_driver=self.driver2, status=Bus.Status.ARRIVING)
        self.bus2.generate_seats()
        update_bus_occupancy(self.bus2, occupied_seats=30, reserved_seats=5, user=self.admin_user, source=SeatOccupancy.Source.ADMIN)
        record_bus_location(self.bus2, latitude=12.9776, longitude=77.5951, speed_kmh=19, is_simulated=True, source=BusLocation.Source.SIMULATION)

    def test_seat_formula_and_constraints(self):
        occ = self.bus1.seat_occupancy
        self.assertEqual(occ.available_seats, 14)
        with self.assertRaises(ValidationError):
            update_bus_occupancy(self.bus1, occupied_seats=-1, reserved_seats=0)
        with self.assertRaises(ValidationError):
            update_bus_occupancy(self.bus1, occupied_seats=40, reserved_seats=10)

    def test_reserve_individual_seat_and_conflict(self):
        available_seat = self.bus1.seats.filter(status='AVAILABLE').first()
        seat, occ, _ = reserve_individual_seat(self.bus1, available_seat.seat_code, self.student_profile, pickup_stop=self.ng)
        self.assertEqual(seat.status, 'RESERVED')
        self.assertEqual(occ.occupied_seats + occ.reserved_seats + occ.available_seats, 45)

        # Another student cannot double-book the reserved seat
        other_user = User.objects.create_user('student_2', 's2@t.edu', 'pass1234', role=User.Role.STUDENT)
        other_profile = StudentProfile.objects.create(
            user=other_user,
            student_id='STU-002',
            transport_student_id='TRN-TEST-002',
            transport_username='trn_student_2',
            transport_status=StudentProfile.TransportStatus.ACTIVE,
            is_transport_active=True,
            assigned_route=self.route,
        )
        with self.assertRaises(ValidationError):
            reserve_individual_seat(self.bus1, seat.seat_code, other_profile, pickup_stop=self.ng)

    def test_bus_comparison_highlights_best_without_hiding_others(self):
        res_eta = build_bus_comparison(self.ng, self.ml, sort_by='eta')
        self.assertEqual(len(res_eta), 2)
        self.assertEqual(sum(1 for b in res_eta if b['is_recommended']), 1)

        res_seats = build_bus_comparison(self.ng, self.ml, sort_by='seats')
        self.assertGreaterEqual(res_seats[0]['available_seats'], res_seats[1]['available_seats'])

    def test_rbac_api_permissions(self):
        c = Client()
        # Student cannot modify bus occupancy or GPS
        c.force_login(self.student_user)
        r = c.post(f'/api/seats/bus/{self.bus1.id}/', {'occupied_seats': 10}, content_type='application/json')
        self.assertEqual(r.status_code, 403)
        r = c.post('/api/tracking/update/', {'bus_id': self.bus1.id, 'latitude': 12.97, 'longitude': 77.59}, content_type='application/json')
        self.assertEqual(r.status_code, 403)

        # Unassigned driver (drv2) cannot update bus1
        c.force_login(self.driver2_user)
        r = c.post(f'/api/seats/bus/{self.bus1.id}/', {'occupied_seats': 10}, content_type='application/json')
        self.assertEqual(r.status_code, 403)
        r = c.post('/api/tracking/update/', {'bus_id': self.bus1.id, 'latitude': 12.97, 'longitude': 77.59}, content_type='application/json')
        self.assertEqual(r.status_code, 403)

        # Assigned driver (drv1) CAN update bus1
        c.force_login(self.driver1_user)
        r = c.post(f'/api/seats/bus/{self.bus1.id}/', {'occupied_seats': 20, 'reserved_seats': 5}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['occupancy']['available_seats'], 20)

        r = c.post('/api/tracking/update/', {'bus_id': self.bus1.id, 'latitude': 12.975, 'longitude': 77.601, 'speed_kmh': 25}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['location']['is_simulated'])

    def test_role_pages_render_ok(self):
        from datetime import time
        from django.utils import timezone
        from trips.models import Trip
        Trip.objects.create(bus=self.bus1, route=self.route, driver=self.driver1, journey_date=timezone.localdate(), scheduled_start=time(8, 0), scheduled_end=time(9, 0), status=Trip.Status.SCHEDULED)

        c = Client()
        # Unauthenticated redirects to login
        self.assertEqual(c.get('/').status_code, 302)
        self.assertEqual(c.get('/login/').status_code, 200)
        self.assertEqual(c.get('/register/').status_code, 200)

        # Student pages
        c.force_login(self.student_user)
        for url in ['/', '/buses/', '/seats/', f'/seats/{self.bus1.id}/', '/tracking/', '/profile/']:
            self.assertEqual(c.get(url).status_code, 200, f'Failed student URL: {url}')
        # Student blocked from admin panel
        self.assertEqual(c.get('/admin-panel/').status_code, 403)

        # Driver page
        c.force_login(self.driver1_user)
        self.assertEqual(c.get('/driver/').status_code, 200)
        self.assertEqual(c.get('/admin-panel/').status_code, 403)

        # Admin pages
        c.force_login(self.admin_user)
        for url in [
            '/admin-panel/',
            '/admin-panel/students/',
            '/admin-panel/buses/',
            '/admin-panel/routes/',
            '/admin-panel/schedules/',
            '/admin-panel/tracking/',
            '/admin-panel/reports/',
            '/admin-panel/settings/',
        ]:
            self.assertEqual(c.get(url).status_code, 200, f'Failed admin URL: {url}')

    def test_compare_and_live_apis(self):
        from datetime import time
        from django.utils import timezone
        from trips.models import Trip
        today = timezone.localdate()
        Trip.objects.create(bus=self.bus1, route=self.route, driver=self.driver1, journey_date=today, scheduled_start=time(8, 0), scheduled_end=time(9, 0), status=Trip.Status.ACTIVE)
        Trip.objects.create(bus=self.bus2, route=self.route, driver=self.driver2, journey_date=today, scheduled_start=time(8, 10), scheduled_end=time(9, 10), status=Trip.Status.SCHEDULED)

        c = Client()
        c.force_login(self.student_user)
        r = c.get(f'/api/buses/compare/?pickup={self.ng.id}&destination={self.ml.id}&sort=seats')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['count'], 2)

        r = c.get(f'/api/tracking/live/?route={self.route.id}&pickup={self.ng.id}')
        self.assertEqual(r.status_code, 200)
        payload = r.json()
        self.assertEqual(len(payload['buses']), 2)
        self.assertIn('college', payload)
        self.assertIn('geometry', payload['routes'][0])
        self.assertIn('shared_routes', payload['routes'][0]['stops'][0])

    def test_nearby_pickup_route_matching(self):
        # Stop slightly off Route 4A (approx 0.15 km from North Gate) matches via proximity
        nearby_stop = BusStop.objects.create(
            code='NB', name='Nearby Junction', short_name='Nearby', latitude=12.9795, longitude=77.5918
        )
        matched = build_bus_comparison(pickup_stop=nearby_stop, sort_by='eta')
        self.assertEqual(len(matched), 2)
        self.assertEqual(matched[0]['matched_via'], 'nearby_stop')
        self.assertLess(matched[0]['match_distance_km'], 2.5)

    def test_auth_all_roles_password_only_and_no_otp(self):
        c = Client()

        # 1. Student login by College Email + Remember Me -> Student Dashboard
        r = c.post('/login/', {'role': 'STUDENT', 'identifier': 's@t.edu', 'password': 'pass1234', 'remember_me': '1'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/')
        self.assertEqual(c.session.get_expiry_age(), 60 * 60 * 24 * 30)
        self.assertEqual(c.get('/').status_code, 200)
        c.get('/logout/')

        # Student login by Student ID (case-insensitive) -> Student Dashboard
        r = c.post('/login/', {'role': 'STUDENT', 'identifier': 'stu-001', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/')
        c.get('/logout/')

        # Student login rejects wrong password & admin email on Student tab
        r = c.post('/login/', {'role': 'STUDENT', 'identifier': 'STU-001', 'password': 'wrong'})
        self.assertEqual(r.status_code, 200)
        r = c.post('/login/', {'role': 'STUDENT', 'identifier': 'a@t.edu', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'matching role tab')

        # 2. Driver login MUST use mobile number + password (email rejected)
        r = c.post('/login/', {'role': 'DRIVER', 'identifier': 'd1@t.edu', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '10-digit mobile number')
        r = c.post('/login/', {'role': 'DRIVER', 'identifier': '+91 98765 00001', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.url.endswith('/driver/'))
        self.assertEqual(c.get('/driver/').status_code, 200)
        c.get('/logout/')

        # 3. Head of Bus Department login uses admin email + password (student email & non-email rejected)
        r = c.post('/login/', {'role': 'ADMIN', 'identifier': 'admin_t', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'email address')
        r = c.post('/login/', {'role': 'ADMIN', 'identifier': 's@t.edu', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Head of Bus Department')
        r = c.post('/login/', {'role': 'ADMIN', 'identifier': 'a@t.edu', 'password': 'pass1234'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.url.endswith('/admin-panel/'))
        self.assertEqual(c.get('/admin-panel/').status_code, 200)
        c.get('/logout/')

        # 4. API login works for all 3 roles with password only
        r = c.post('/api/accounts/login/', {'role': 'STUDENT', 'identifier': 'STU-001', 'password': 'pass1234'}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['redirect_url'], '/')
        c.post('/api/accounts/logout/')

        r = c.post('/api/accounts/login/', {'role': 'DRIVER', 'identifier': '9876500001', 'password': 'pass1234'}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['redirect_url'], '/driver/')
        c.post('/api/accounts/logout/')

        r = c.post('/api/accounts/login/', {'role': 'ADMIN', 'identifier': 'a@t.edu', 'password': 'pass1234'}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['redirect_url'], '/admin-panel/')
        c.post('/api/accounts/logout/')

        # 5. Forgot password still works; OTP endpoints are completely removed (404)
        self.assertEqual(c.get('/password-reset/').status_code, 200)
        for gone in ['/verify-email/', '/verify-mobile/', '/api/accounts/otp/send/', '/api/accounts/mobile-otp/send/']:
            self.assertEqual(c.get(gone).status_code, 404, f'Expected 404 for removed OTP URL: {gone}')

        # 6. Duplicate email / Student ID rejected on registration
        r = c.post('/register/', {
            'full_name': 'Dup Student',
            'student_id': 'STU-001',
            'email': 's@t.edu',
            'phone': '9876543210',
            'department': 'CSE',
            'year_of_study': 2,
            'password': 'password123',
            'confirm_password': 'password123',
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already registered')
        self.assertContains(r, 'already exists')

        # 7. New Student registration logs straight into Student Dashboard (no OTP)
        r = c.post('/register/', {
            'full_name': 'Direct Student',
            'student_id': 'STU-NEW-01',
            'email': 'newstudent@college.edu',
            'phone': '9988776655',
            'department': 'ECE',
            'year_of_study': 2,
            'password': 'password123',
            'confirm_password': 'password123',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/')
        self.assertEqual(c.get('/').status_code, 200)
        # Profile email change saves cleanly without OTP; duplicate email still rejected
        r = c.post('/profile/', {
            'first_name': 'Direct', 'last_name': 'Student', 'email': self.admin_user.email,
            'phone': '9988776655', 'department': 'ECE', 'year_of_study': 2,
        })
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already exists')
        r = c.post('/profile/', {
            'first_name': 'Direct', 'last_name': 'Student', 'email': 'updated@college.edu',
            'phone': '9988776655', 'department': 'ECE', 'year_of_study': 2,
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/profile/')

    def test_distance_formatting_and_eta_basis(self):
        from tracking.services import compute_distance_and_eta, format_distance
        self.assertEqual(format_distance(0.85), '850 metres')
        self.assertEqual(format_distance(2.43), '2.4 km')
        res = compute_distance_and_eta(16.8145, 81.5269, 16.8200, 81.5300, speed_kmh=22, use_road_api=False)
        self.assertEqual(res['distance_source'], 'straight_line')
        self.assertIn('no live traffic', res['eta_basis'])
        self.assertEqual(res['eta_status_label'], 'Approaching pickup point')

    def test_booking_confirmation_history_and_cancel_release(self):
        from seats.models import BookingHistory
        from seats.services import cancel_reservation
        available_seat = self.bus1.seats.filter(status='AVAILABLE').first()
        seat, occ, res = reserve_individual_seat(
            self.bus1,
            available_seat.seat_code,
            self.student_profile,
            pickup_stop=self.ng,
            destination_stop=self.ml,
        )
        self.assertTrue(res.booking_code.startswith('BK-'))
        self.assertEqual(res.status, 'CONFIRMED')
        self.assertEqual(BookingHistory.objects.filter(reservation=res).count(), 2)

        c = Client()
        c.force_login(self.student_user)
        self.assertEqual(c.get('/bookings/').status_code, 200)
        self.assertEqual(c.get(f'/bookings/{res.booking_code}/').status_code, 200)
        self.assertEqual(c.get('/api/seats/reservations/').status_code, 200)

        # Other student cannot cancel someone else's booking
        other_user = User.objects.create_user('s_other', 'o@t.edu', 'pass1234', role=User.Role.STUDENT)
        StudentProfile.objects.create(user=other_user, student_id='STU-999')
        c.force_login(other_user)
        r = c.post(f'/api/seats/reservations/{res.booking_code}/cancel/')
        self.assertEqual(r.status_code, 403)

        # Owner cancels -> seat released back to AVAILABLE
        cancelled, occ_after = cancel_reservation(res, actor=self.student_user, note='Plan changed')
        seat.refresh_from_db()
        self.assertEqual(cancelled.status, 'CANCELLED')
        self.assertEqual(seat.status, 'AVAILABLE')
        self.assertEqual(occ_after.available_seats, occ.available_seats + 1)
        self.assertTrue(BookingHistory.objects.filter(reservation=res, action='CANCELLED').exists())

    def test_three_role_rbac_and_no_privilege_escalation(self):
        c = Client()
        # Public registration CANNOT grant ADMIN or DRIVER role and logs student straight in (OTP disabled by default)
        r = c.post('/register/', {
            'full_name': 'Sneaky User',
            'student_id': 'STU-ESC-01',
            'email': 'sneaky@t.edu',
            'phone': '9999988888',
            'department': 'CSE',
            'year_of_study': 1,
            'password': 'password123',
            'confirm_password': 'password123',
            'role': 'ADMIN',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/')
        esc_user = User.objects.get(email='sneaky@t.edu')
        self.assertEqual(esc_user.role, User.Role.STUDENT)
        c.get('/logout/')

        # Student & Driver blocked from Head of Bus Department bookings page
        c.force_login(self.student_user)
        self.assertEqual(c.get('/admin-panel/bookings/').status_code, 403)
        self.assertEqual(c.get('/driver/').status_code, 403)
        c.force_login(self.driver1_user)
        self.assertEqual(c.get('/admin-panel/bookings/').status_code, 403)
        self.assertEqual(c.get('/driver/').status_code, 200)

        # Head of Bus Department can access bookings & deactivate student
        c.force_login(self.admin_user)
        self.assertEqual(c.get('/admin-panel/bookings/').status_code, 200)
        r = c.post('/admin-panel/students/', {'action': 'toggle_active', 'student_id': self.student_profile.id})
        self.assertEqual(r.status_code, 302)
        self.student_user.refresh_from_db()
        self.assertFalse(self.student_user.is_active)

    def test_bus_numbering_1_to_60_and_trip_lifecycle_with_history(self):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from django.db import IntegrityError

        # Range validation: 0 and 61 rejected by validators
        bad_bus = Bus(bus_number=61, bus_code='BAD', registration_number='AP-37-BAD', name='Bad')
        with self.assertRaises(DjangoValidationError):
            bad_bus.full_clean()

        # Assign valid bus_number=1 and confirm duplicate rejected
        self.bus1.bus_number = 1
        self.bus1.assigned_area = 'Test Area'
        self.bus1.save()
        self.assertEqual(self.bus1.display_label, 'Bus 1')
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Bus.objects.create(bus_number=1, bus_code='DUP', registration_number='AP-37-DUP', name='Dup')

        # Assigned driver starts Real GPS trip
        c = Client()
        c.force_login(self.driver1_user)
        r = c.post('/api/trips/start/', {'bus_id': self.bus1.id, 'is_simulation': False}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        trip_id = r.json()['trip']['id']

        # Real GPS update succeeds
        r = c.post('/api/tracking/update/', {
            'bus_id': self.bus1.id, 'latitude': 16.815, 'longitude': 81.528, 'speed_kmh': 24, 'is_simulated': False,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 200)

        # Cannot mix Simulated GPS into Real GPS trip
        r = c.post('/api/tracking/update/', {
            'bus_id': self.bus1.id, 'latitude': 16.816, 'longitude': 81.529, 'is_simulated': True,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 409)

        # Pause rejects GPS update; Resume re-enables
        self.assertEqual(c.post(f'/api/trips/{trip_id}/pause/', content_type='application/json').status_code, 200)
        r = c.post('/api/tracking/update/', {
            'bus_id': self.bus1.id, 'latitude': 16.816, 'longitude': 81.529, 'is_simulated': False,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(c.post(f'/api/trips/{trip_id}/resume/', content_type='application/json').status_code, 200)

        # GPS history accessible by assigned driver, forbidden to unassigned driver
        r = c.get(f'/api/tracking/history/{trip_id}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['count'], 1)
        c.force_login(self.driver2_user)
        self.assertEqual(c.get(f'/api/tracking/history/{trip_id}/').status_code, 403)
        self.assertEqual(c.post(f'/api/trips/{trip_id}/end/', content_type='application/json').status_code, 403)

        # Assigned driver ends trip
        c.force_login(self.driver1_user)
        r = c.post(f'/api/trips/{trip_id}/end/', content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['trip']['status'], 'COMPLETED')

    def test_strict_pickup_location_and_change_request_rules(self):
        from datetime import time
        from decimal import Decimal
        from django.utils import timezone
        from accounts.models import PickupChangeRequest
        from accounts.services import approve_pickup_change_request, submit_pickup_change_request
        from routes.models import TransportFee
        from trips.models import Trip

        today = timezone.localdate()
        # Two VERY close stops (approx 0.15 km apart!) on DIFFERENT routes + shared campus destination
        stop_a = BusStop.objects.create(
            code='STOPA', name='Stop A', short_name='Stop A',
            latitude=16.820000, longitude=81.520000, is_verified=True, is_active=True,
        )
        stop_b = BusStop.objects.create(
            code='STOPB', name='Stop B', short_name='Stop B',
            latitude=16.821000, longitude=81.520500, is_verified=True, is_active=True,
        )
        stop_shared = BusStop.objects.create(
            code='STOPC', name='Shared Stop C', short_name='Shared C',
            latitude=16.817000, longitude=81.524000, is_verified=True, is_active=True,
        )
        campus = BusStop.objects.create(
            code='CAMP', name='Campus Dest', short_name='Campus',
            latitude=16.814500, longitude=81.526900, is_verified=True, is_active=True,
        )

        route_a = Route.objects.create(route_code='RA', name='Route A', start_location='Stop A', destination='Campus', annual_transport_fee=Decimal('10000.00'))
        RouteStop.objects.create(route=route_a, stop=stop_a, sequence_order=1, scheduled_offset_minutes=0)
        RouteStop.objects.create(route=route_a, stop=stop_shared, sequence_order=2, scheduled_offset_minutes=5)
        RouteStop.objects.create(route=route_a, stop=campus, sequence_order=3, scheduled_offset_minutes=12)

        route_b = Route.objects.create(route_code='RB', name='Route B', start_location='Stop B', destination='Campus', annual_transport_fee=Decimal('14000.00'))
        RouteStop.objects.create(route=route_b, stop=stop_b, sequence_order=1, scheduled_offset_minutes=0)
        RouteStop.objects.create(route=route_b, stop=stop_shared, sequence_order=2, scheduled_offset_minutes=5)
        RouteStop.objects.create(route=route_b, stop=campus, sequence_order=3, scheduled_offset_minutes=12)

        TransportFee.objects.create(academic_year='2026-27', stop=stop_a, route=route_a, amount=Decimal('10000.00'))
        TransportFee.objects.create(academic_year='2026-27', stop=stop_b, route=route_b, amount=Decimal('14000.00'))

        bus_a = Bus.objects.create(bus_number=11, bus_code='Bus 11', registration_number='AP-37-TA-11', name='Bus 11', total_capacity=30, assigned_route=route_a, status=Bus.Status.ON_TIME)
        bus_b = Bus.objects.create(bus_number=12, bus_code='Bus 12', registration_number='AP-37-TB-12', name='Bus 12', total_capacity=30, assigned_route=route_b, status=Bus.Status.ON_TIME)
        bus_a.generate_seats()
        bus_b.generate_seats()
        update_bus_occupancy(bus_a, occupied_seats=5, reserved_seats=0, user=self.admin_user)
        update_bus_occupancy(bus_b, occupied_seats=5, reserved_seats=0, user=self.admin_user)
        Trip.objects.create(bus=bus_a, route=route_a, journey_date=today, scheduled_start=time(8, 0), scheduled_end=time(8, 30), status=Trip.Status.SCHEDULED)
        Trip.objects.create(bus=bus_b, route=route_b, journey_date=today, scheduled_start=time(8, 0), scheduled_end=time(8, 30), status=Trip.Status.SCHEDULED)

        ua = User.objects.create_user('stu_a', 'sa@t.edu', 'pass1234', role=User.Role.STUDENT)
        sa = StudentProfile.objects.create(
            user=ua, student_id='ROLL-A', transport_student_id='TRN-A', transport_username='trn_a',
            transport_status=StudentProfile.TransportStatus.ACTIVE, is_transport_active=True,
            default_pickup_stop=stop_a, default_destination_stop=campus, assigned_route=route_a,
        )
        ub = User.objects.create_user('stu_b', 'sb@t.edu', 'pass1234', role=User.Role.STUDENT)
        sb = StudentProfile.objects.create(
            user=ub, student_id='ROLL-B', transport_student_id='TRN-B', transport_username='trn_b',
            transport_status=StudentProfile.TransportStatus.ACTIVE, is_transport_active=True,
            default_pickup_stop=stop_b, default_destination_stop=campus, assigned_route=route_b,
        )
        uc = User.objects.create_user('stu_c', 'sc@t.edu', 'pass1234', role=User.Role.STUDENT)
        StudentProfile.objects.create(
            user=uc, student_id='ROLL-C', transport_student_id='TRN-C', transport_username='trn_c',
            transport_status=StudentProfile.TransportStatus.ACTIVE, is_transport_active=True,
            default_pickup_stop=stop_shared, default_destination_stop=campus, assigned_route=route_a,
        )

        # 1. Student A sees ONLY Bus 11 (NOT Bus 12, even though Stop B is 0.15 km away!)
        c = Client()
        c.force_login(ua)
        r = c.get(f'/api/buses/compare/?pickup={stop_b.id}&destination={campus.id}')
        self.assertEqual(r.status_code, 200)
        bus_ids_a = [x['bus_id'] for x in r.json()['buses']]
        self.assertEqual(bus_ids_a, [bus_a.id])

        # 2. Student B sees ONLY Bus 12
        c.force_login(ub)
        r = c.get('/api/buses/compare/')
        self.assertEqual([x['bus_id'] for x in r.json()['buses']], [bus_b.id])

    def test_demo_login_dev_only_and_blocked_in_production(self):
        from django.test import override_settings

        # Seed synthetic demo accounts matching demo_login_view allowlist
        u_sp = User.objects.create_user('demo_sp', 'ananya.t01@test.campustransit.local', 'pw1', role=User.Role.STUDENT)
        StudentProfile.objects.create(user=u_sp, student_id='DEMO-S1', is_transport_active=True, transport_status=StudentProfile.TransportStatus.ACTIVE, transport_student_id='TRN-DEMO-1')
        u_su = User.objects.create_user('demo_su', 'bhavana.t11@test.campustransit.local', 'pw2', role=User.Role.STUDENT)
        StudentProfile.objects.create(user=u_su, student_id='DEMO-S2', is_transport_active=False, transport_status=StudentProfile.TransportStatus.PENDING_PAYMENT)
        User.objects.create_user('demo_dr', 'drv_ramesh@test.campustransit.local', 'pw3', role=User.Role.DRIVER, phone='9000000101')
        User.objects.create_user('demo_hd', 'hod.test@test.campustransit.local', 'pw4', role=User.Role.ADMIN)

        c = Client()
        # 1. Production (DEBUG=False) completely hides buttons & returns 404 on every demo endpoint
        with override_settings(DEBUG=False, DEMO_LOGIN_ENABLED=True):
            r = c.get('/login/')
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, 'Demo Quick Login')
            for role_key in ('student', 'student_unpaid', 'driver', 'admin'):
                self.assertEqual(c.post(f'/demo-login/{role_key}/').status_code, 404)

        # 2. Local dev (DEBUG=True, DEMO_LOGIN_ENABLED=True) shows buttons (with no passwords) and signs in only demo users
        with override_settings(DEBUG=True, DEMO_LOGIN_ENABLED=True):
            r = c.get('/login/')
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'Demo Quick Login')
            self.assertNotContains(r, 'HodTest@2026')
            self.assertNotContains(r, 'DriverTest@2026')
            self.assertNotContains(r, 'StudentTest@2026')

            r = c.post('/demo-login/student/')
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.url, '/')
            c.get('/logout/')

            r = c.post('/demo-login/student_unpaid/')
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.url, '/')
            c.get('/logout/')

            r = c.post('/demo-login/driver/')
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r.url.endswith('/driver/'))
            c.get('/logout/')

            r = c.post('/demo-login/admin/')
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r.url.endswith('/admin-panel/'))

    def test_client_demo_mode_security_and_isolation(self):
        from django.test import override_settings
        from accounts.demo import DEMO_HEAD_EMAIL

        # Synthetic demo accounts (plus existing real self.student_user / self.admin_user in setUp!)
        u_sp = User.objects.create_user('c_demo_sp', 'ananya.t01@test.campustransit.local', 'unused1', role=User.Role.STUDENT)
        StudentProfile.objects.create(
            user=u_sp, student_id='DEMO-24B01', is_transport_active=True,
            transport_status=StudentProfile.TransportStatus.ACTIVE, transport_student_id='TRN-DEMO-24B01',
            default_pickup_stop=self.ng, default_destination_stop=self.ml, assigned_route=self.route,
        )
        u_su = User.objects.create_user('c_demo_su', 'bhavana.t11@test.campustransit.local', 'unused2', role=User.Role.STUDENT)
        StudentProfile.objects.create(
            user=u_su, student_id='DEMO-24B11', is_transport_active=False,
            transport_status=StudentProfile.TransportStatus.PENDING_PAYMENT,
            default_pickup_stop=self.ng, default_destination_stop=self.ml,
        )
        u_dr = User.objects.create_user('c_demo_dr', 'drv_ramesh@test.campustransit.local', 'unused3', role=User.Role.DRIVER, phone='9000000101')
        drv_prof = DriverProfile.objects.create(user=u_dr, employee_id='DRV-DEMO-1', license_number='LIC-DEMO-1')
        demo_bus = Bus.objects.create(bus_number=21, bus_code='Bus 21', registration_number='AP-37-DEMO-21', name='Bus 21', total_capacity=30, assigned_route=self.route, assigned_driver=drv_prof, status=Bus.Status.ON_TIME)
        demo_bus.generate_seats()

        c = Client()
        # 1. Production without access code keeps Client Demo completely off (404)
        with override_settings(DEBUG=False, CLIENT_DEMO_ENABLED=True, CLIENT_DEMO_ACCESS_CODE=''):
            self.assertEqual(c.get('/demo/').status_code, 404)
            self.assertNotContains(c.get('/login/'), 'Explore Demo')

        # 2. Production WITH access code enables Client Demo cleanly
        prod_demo = {'DEBUG': False, 'DEMO_LOGIN_ENABLED': False, 'CLIENT_DEMO_ENABLED': True, 'CLIENT_DEMO_ACCESS_CODE': 'CLIENT-2026'}
        with override_settings(**prod_demo):
            r = c.get('/login/')
            self.assertContains(r, 'Explore Demo')
            self.assertNotContains(r, 'Demo Quick Login')
            self.assertNotContains(r, 'CLIENT-2026')

            # Wrong code rejected
            r = c.post('/demo/enter/', {'demo_role': 'head', 'access_code': 'WRONG'})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r.url.endswith('/demo/'))

            # Valid code logs in restricted non-superuser Demo Dept Head
            r = c.post('/demo/enter/', {'demo_role': 'head', 'access_code': 'CLIENT-2026'})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r.url.endswith('/admin-panel/'))

            hod_demo = User.objects.get(email=DEMO_HEAD_EMAIL)
            self.assertFalse(hod_demo.is_superuser)
            self.assertFalse(hod_demo.is_staff)
            self.assertNotEqual(hod_demo.email, self.admin_user.email)

            # Demo Head sees banner, CANNOT see real student, CANNOT access django-admin, CANNOT delete/mutate!
            r = c.get('/admin-panel/students/')
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'CLIENT DEMO MODE')
            self.assertContains(r, 'DEMO-24B01')
            self.assertNotContains(r, 'STU-001')  # real student hidden!

            self.assertEqual(c.get('/django-admin/').status_code, 403)
            r = c.post('/admin-panel/students/', {'action': 'delete', 'student_id': self.student_profile.id})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(StudentProfile.objects.filter(pk=self.student_profile.id).exists())  # untouched!
            self.assertEqual(c.post(f'/api/seats/bus/{self.bus1.id}/', {'occupied_seats': 0}, content_type='application/json').status_code, 403)

            # Demo Exit logs out cleanly
            self.assertEqual(c.get('/demo/exit/').status_code, 302)

            # Demo Driver blocked from Real GPS mode, allowed Simulation Mode
            r = c.post('/demo/enter/', {'demo_role': 'driver', 'access_code': 'CLIENT-2026'})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r.url.endswith('/driver/'))
            self.assertEqual(c.post('/api/trips/start/', {'bus_id': demo_bus.id, 'is_simulation': False}, content_type='application/json').status_code, 403)
            self.assertEqual(c.post('/api/trips/start/', {'bus_id': demo_bus.id, 'is_simulation': True}, content_type='application/json').status_code, 200)
            c.get('/demo/exit/')

            # Demo Student (paid & unpaid) both work and cannot mutate shared profile email
            r = c.post('/demo/enter/', {'demo_role': 'student', 'access_code': 'CLIENT-2026'})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.url, '/')
            c.post('/profile/', {'first_name': 'Hacked', 'last_name': 'X', 'email': 'hack@x.com', 'phone': '111', 'department': 'CSE', 'year_of_study': 1})
            u_sp.refresh_from_db()
            self.assertEqual(u_sp.email, 'ananya.t01@test.campustransit.local')
            c.get('/demo/exit/')

            r = c.post('/demo/enter/', {'demo_role': 'student_unpaid', 'access_code': 'CLIENT-2026'})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.url, '/')
            self.assertEqual(c.get('/api/buses/compare/').json()['count'], 0)

            # Lockout after 5 failed access codes on a fresh session
            c2 = Client()
            for _ in range(5):
                c2.post('/demo/enter/', {'demo_role': 'student', 'access_code': 'BAD'})
            self.assertGreater(c2.session.get('demo_lock_until', 0), 0)
            r_locked = c2.post('/demo/enter/', {'demo_role': 'student', 'access_code': 'CLIENT-2026'})
            self.assertEqual(r_locked.status_code, 302)
            self.assertTrue(r_locked.url.endswith('/demo/'))

    def test_ensure_demo_data_fresh_rolls_only_demo_records(self):
        from datetime import time, timedelta
        from django.utils import timezone
        from accounts.demo import ensure_demo_data_fresh
        from tracking.models import BusLocation
        from trips.models import Trip

        today = timezone.localdate()
        four_days_ago = today - timedelta(days=4)

        # Create a demo driver + bus + stale trip + stale simulated GPS ping
        old_start = timezone.now() - timedelta(days=4)
        demo_du = User.objects.create_user(username='drv_fresh', email='drv_fresh@test.campustransit.local', password='pw', role=User.Role.DRIVER, phone='9000000777')
        demo_dp = DriverProfile.objects.create(user=demo_du, employee_id='DRV-FRESH', license_number='AP00F')
        demo_bus = Bus.objects.create(bus_number=42, bus_code='BUS-42', registration_number='AP37TD0042', name='Bus 42', total_capacity=30, assigned_route=self.route, assigned_driver=demo_dp)
        demo_trip = Trip.objects.create(bus=demo_bus, route=self.route, driver=demo_dp, status=Trip.Status.ACTIVE, is_simulation=True, journey_date=four_days_ago, scheduled_start=time(7, 30), scheduled_end=time(8, 30), actual_start=old_start)
        demo_loc = BusLocation.objects.create(bus=demo_bus, trip=demo_trip, latitude=16.8145, longitude=81.5269, speed_kmh=25, source=BusLocation.Source.SIMULATION, is_simulated=True)
        BusLocation.objects.filter(pk=demo_loc.pk).update(recorded_at=old_start)

        # Create a real (non-demo) trip + real GPS ping that must NOT be altered
        real_trip = Trip.objects.create(bus=self.bus1, route=self.route, driver=self.driver1, status=Trip.Status.SCHEDULED, is_simulation=False, journey_date=four_days_ago, scheduled_start=time(7, 30), scheduled_end=time(8, 30))
        real_loc = BusLocation.objects.create(bus=self.bus1, trip=real_trip, latitude=16.8145, longitude=81.5269, speed_kmh=20, source=BusLocation.Source.GPS, is_simulated=False)
        BusLocation.objects.filter(pk=real_loc.pk).update(recorded_at=old_start)

        ensure_demo_data_fresh(refresh_gps=True)

        demo_trip.refresh_from_db()
        demo_loc.refresh_from_db()
        real_trip.refresh_from_db()
        real_loc.refresh_from_db()

        self.assertEqual(demo_trip.journey_date, today)
        self.assertLess((timezone.now() - demo_loc.recorded_at).total_seconds(), 15)
        self.assertEqual(real_trip.journey_date, four_days_ago)
        self.assertGreater((timezone.now() - real_loc.recorded_at).total_seconds(), 86400)
