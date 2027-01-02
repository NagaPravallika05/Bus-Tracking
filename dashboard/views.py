"""Authentication and Student Portal views matching Stitch designs."""
from datetime import date, timedelta
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.auth_utils import authenticate_by_role
from accounts.models import StudentProfile, User
from accounts.permissions import role_required
from buses.models import Bus
from routes.models import BusStop, Route
from seats.models import BookingHistory, SeatReservation
from seats.services import cancel_reservation, ensure_occupancy
from tracking.services import build_bus_comparison, get_latest_location, serialize_location_payload
from trips.models import StudentJourney, Trip
from .forms import StudentProfileUpdateForm, StudentRegistrationForm


@never_cache
@ensure_csrf_cookie
def login_view(request):
    if request.user.is_authenticated:
        return redirect(request.user.get_home_url())
    error = None
    selected_role = (request.POST.get('role') or request.GET.get('role') or User.Role.STUDENT).upper()
    if selected_role not in (User.Role.STUDENT, User.Role.DRIVER, User.Role.ADMIN):
        selected_role = User.Role.STUDENT

    if request.method == 'POST':
        identifier = (request.POST.get('identifier') or request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        remember = request.POST.get('remember_me') == '1'
        user, err = authenticate_by_role(request, selected_role, identifier, password)
        if err:
            error = err
        elif user is not None:
            login(request, user)
            request.session.set_expiry(60 * 60 * 24 * 30 if remember else 0)
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect(user.get_home_url())

    from accounts.demo import is_client_demo_enabled
    return render(request, 'auth/login.html', {
        'error': error,
        'selected_role': selected_role,
        'next': request.GET.get('next', ''),
        'demo_login_enabled': bool(settings.DEBUG and getattr(settings, 'DEMO_LOGIN_ENABLED', False)),
        'client_demo_enabled': is_client_demo_enabled(),
    })


@never_cache
@ensure_csrf_cookie
def demo_portal_view(request):
    """Professional Client Demo Mode role selector gated by CLIENT_DEMO_ACCESS_CODE in production."""
    from django.http import Http404
    from accounts.demo import DEMO_ROLES, is_client_demo_enabled, requires_demo_access_code

    if not is_client_demo_enabled():
        raise Http404('Client Demo Mode is currently disabled.')

    return render(request, 'auth/demo_portal.html', {
        'demo_roles': list(DEMO_ROLES.values()),
        'requires_code': requires_demo_access_code(),
        'code_verified': bool(request.session.get('demo_code_verified')),
    })


@never_cache
def demo_enter_view(request):
    """Validate optional/required Client Demo Access Code and sign in to a synthetic demo role."""
    from django.http import Http404
    from accounts.demo import (
        ensure_demo_data_fresh,
        get_demo_user,
        is_client_demo_enabled,
        requires_demo_access_code,
        verify_demo_access_code,
    )

    if not is_client_demo_enabled():
        raise Http404('Client Demo Mode is currently disabled.')
    if request.method != 'POST':
        return redirect('demo_portal')

    now_ts = int(timezone.now().timestamp())
    lock_until = int(request.session.get('demo_lock_until', 0) or 0)
    if lock_until > now_ts:
        wait_min = max(1, (lock_until - now_ts + 59) // 60)
        messages.error(request, f'Too many invalid demo access codes. Please try again in {wait_min} minute(s).')
        return redirect('demo_portal')

    if requires_demo_access_code() and not request.session.get('demo_code_verified'):
        access_code = request.POST.get('access_code', '')
        if not verify_demo_access_code(access_code):
            fails = int(request.session.get('demo_code_fails', 0) or 0) + 1
            request.session['demo_code_fails'] = fails
            if fails >= 5:
                request.session['demo_lock_until'] = now_ts + 15 * 60
                request.session['demo_code_fails'] = 0
                messages.error(request, 'Too many invalid access codes. Locked for 15 minutes.')
            else:
                messages.error(request, f'Invalid demo access code. {5 - fails} attempt(s) remaining.')
            return redirect('demo_portal')
        request.session['demo_code_verified'] = True
        request.session['demo_code_fails'] = 0

    role_key = (request.POST.get('demo_role') or '').strip().lower()
    demo_user = get_demo_user(role_key)
    if demo_user is None:
        messages.error(request, 'Selected demo account is unavailable. Please run demo data seeding.')
        return redirect('demo_portal')

    ensure_demo_data_fresh(refresh_gps=True)
    login(request, demo_user)
    request.session['is_client_demo'] = True
    request.session.set_expiry(60 * 60 * 2)  # 2-hour sandbox session
    messages.info(request, f'Entered Client Demo Mode as {demo_user.display_name}. Sample demo data is active and sandbox rules apply.')
    return redirect(demo_user.get_home_url())


def demo_exit_view(request):
    logout(request)
    return redirect('login')


def demo_login_view(request, demo_role):
    """Dev-only CSRF-protected quick login for clearly marked synthetic demo accounts.
    Strictly disabled (404) whenever DEBUG=False or DEMO_LOGIN_ENABLED=False.
    """
    from django.conf import settings
    from django.http import Http404
    from django.views.decorators.http import require_POST

    if not (settings.DEBUG and getattr(settings, 'DEMO_LOGIN_ENABLED', False)):
        raise Http404('Demo login is disabled.')
    if request.method != 'POST':
        return redirect('login')

    # Strictly allow ONLY synthetic @test.campustransit.local demo records (never real users).
    demo_accounts = {
        'student': ('ananya.t01@test.campustransit.local', User.Role.STUDENT),
        'student_unpaid': ('bhavana.t11@test.campustransit.local', User.Role.STUDENT),
        'driver': ('drv_ramesh@test.campustransit.local', User.Role.DRIVER),
        'admin': ('hod.test@test.campustransit.local', User.Role.ADMIN),
    }
    entry = demo_accounts.get((demo_role or '').lower())
    if not entry:
        raise Http404('Invalid demo account.')
    email, expected_role = entry
    user = User.objects.filter(email__iexact=email, role=expected_role, is_active=True).first()
    if not user:
        messages.error(request, 'Demo account not seeded. Run: python manage.py seed_transport_test_data')
        return redirect('login')

    login(request, user)
    messages.info(request, f'Signed in to LOCAL DEMO account: {user.display_name} ({user.get_role_display()}).')
    return redirect(user.get_home_url())


@never_cache
def register_view(request):
    if request.user.is_authenticated:
        return redirect(request.user.get_home_url())
    if request.method == 'POST':
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            parts = cd['full_name'].strip().split(None, 1)
            first_name = parts[0]
            last_name = parts[1] if len(parts) > 1 else ''
            base_username = cd['student_id'].lower().replace(' ', '')
            username = base_username
            counter = 1
            while User.objects.filter(username__iexact=username).exists():
                username = f'{base_username}_{counter}'
                counter += 1
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    email=cd['email'].lower(),
                    password=cd['password'],
                    first_name=first_name,
                    last_name=last_name,
                    phone=cd['phone'],
                    role=User.Role.STUDENT,
                )
                StudentProfile.objects.create(
                    user=user,
                    student_id=cd['student_id'].upper(),
                    department=cd['department'],
                    year_of_study=cd['year_of_study'],
                )
            login(request, user)
            messages.success(request, f'Welcome to College Bus, {user.display_name}! Your account is ready.')
            return redirect(user.get_home_url())
    else:
        form = StudentRegistrationForm()
    return render(request, 'auth/register.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('login')


def _get_student_stops(request):
    """Resolve active pickup & destination stops.
    For STUDENTS with an approved pickup location, strictly lock pickup to their approved stop
    so query params cannot reveal or book buses from another pickup location.
    """
    stops = list(BusStop.objects.filter(is_active=True).order_by('name'))
    profile = getattr(request.user, 'student_profile', None)
    dest_id = request.GET.get('destination')
    dest = BusStop.objects.filter(pk=dest_id).first() if dest_id and dest_id.isdigit() else None

    if request.user.is_student and profile:
        pickup = profile.default_pickup_stop
        if dest is None:
            dest = profile.default_destination_stop
        if dest is None and stops:
            dest = stops[-1]
        return stops, pickup, dest

    pickup_id = request.GET.get('pickup')
    pickup = BusStop.objects.filter(pk=pickup_id).first() if pickup_id and pickup_id.isdigit() else None
    if pickup is None and profile and profile.default_pickup_stop:
        pickup = profile.default_pickup_stop
    if dest is None and profile and profile.default_destination_stop:
        dest = profile.default_destination_stop
    if pickup is None and stops:
        pickup = stops[0]
    if dest is None and stops:
        dest = stops[-1]
    return stops, pickup, dest


@login_required
def home_redirect(request):
    if request.user.is_admin_role:
        return redirect('admin_overview')
    if request.user.is_driver:
        return redirect('driver_dashboard')
    return student_dashboard(request)


@login_required
def student_dashboard(request):
    if request.user.is_admin_role and request.GET.get('view') != 'student':
        return redirect('admin_overview')
    if request.user.is_driver and request.GET.get('view') != 'student':
        return redirect('driver_dashboard')

    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=True)

    stops, pickup, dest = _get_student_stops(request)
    profile = getattr(request.user, 'student_profile', None)
    if request.user.is_student and (not profile or not profile.can_reserve_seats or not pickup):
        compared = []
    else:
        compared = build_bus_comparison(
            pickup_stop=pickup,
            destination_stop=dest,
            sort_by='eta',
            strict_exact_stop=request.user.is_student,
            require_operational=request.user.is_student,
            require_open_trip=request.user.is_student,
        )

    total_buses = len(compared)
    buses_with_seats = sum(1 for item in compared if item['available_seats'] > 0)
    total_available_seats = sum(item['available_seats'] for item in compared)
    total_capacity_sum = sum(item['total_seats'] for item in compared)
    next_bus = next((item for item in compared if item['eta_minutes'] is not None), compared[0] if compared else None)

    # Order nearby cards: Recommended first, then fastest others (show top 3 matching Stitch layout)
    recommended = [item for item in compared if item['is_recommended']]
    others = [item for item in compared if not item['is_recommended']]
    nearby_buses = (recommended + others)[:3]

    active_route_label = compared[0]['route_code'] if compared else (pickup.name if pickup else 'Assigned Route')

    # Recently viewed journeys (unique by bus, latest 2)
    profile = getattr(request.user, 'student_profile', None)
    recent_items = []
    if profile:
        seen = set()
        for j in StudentJourney.objects.filter(student=profile).select_related('bus__assigned_route', 'bus__seat_occupancy')[:10]:
            if j.bus_id not in seen:
                seen.add(j.bus_id)
                match = next((x for x in compared if x['bus_id'] == j.bus_id), None)
                recent_items.append({
                    'bus': j.bus,
                    'eta_minutes': match['eta_minutes'] if match else None,
                    'available_seats': j.bus.available_seats,
                    'route_title': j.bus.assigned_route.display_title if j.bus.assigned_route else 'Unassigned',
                })
                if len(recent_items) == 2:
                    break
    if not recent_items:
        for item in nearby_buses[:2]:
            recent_items.append({
                'bus': item['bus'],
                'eta_minutes': item['eta_minutes'],
                'available_seats': item['available_seats'],
                'route_title': item['route_title'],
            })

    return render(request, 'student/dashboard.html', {
        'active_nav': 'dashboard',
        'stops': stops,
        'pickup': pickup,
        'destination': dest,
        'route_label': active_route_label,
        'total_buses': total_buses,
        'buses_with_seats': buses_with_seats,
        'total_available_seats': total_available_seats,
        'total_capacity_sum': total_capacity_sum,
        'next_bus': next_bus,
        'nearby_buses': nearby_buses,
        'recent_buses': recent_items,
        'all_bus_count': total_buses,
    })


@login_required
def available_buses_view(request):
    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=True)
    stops, pickup, dest = _get_student_stops(request)
    sort_by = request.GET.get('sort', 'eta')
    route_id = request.GET.get('route')
    journey_date_str = (request.GET.get('date') or timezone.localdate().isoformat()).strip()
    try:
        journey_date = date.fromisoformat(journey_date_str)
    except ValueError:
        journey_date = timezone.localdate()
        journey_date_str = journey_date.isoformat()

    profile = getattr(request.user, 'student_profile', None)
    if request.user.is_student:
        rid = None
        if not profile or not profile.can_reserve_seats or not pickup:
            compared = []
        else:
            compared = build_bus_comparison(
                pickup_stop=pickup,
                destination_stop=dest,
                sort_by=sort_by,
                strict_exact_stop=True,
                require_operational=True,
                require_open_trip=True,
                require_available_seats=True,
                journey_date=journey_date,
            )
    else:
        rid = int(route_id) if route_id and route_id.isdigit() else None
        compared = build_bus_comparison(
            pickup_stop=None if rid else pickup,
            destination_stop=None if rid else dest,
            route_id=rid,
            sort_by=sort_by,
        )
        explicit_search = bool(request.GET.get('pickup') or request.GET.get('destination') or rid)
        if not compared and not explicit_search:
            compared = build_bus_comparison(sort_by=sort_by)

    route_obj = Route.objects.filter(pk=rid).first() if rid else (
        compared[0]['bus'].assigned_route if compared else Route.objects.first()
    )
    all_routes = Route.objects.filter(is_active=True)
    seats_available_count = sum(1 for item in compared if item['available_seats'] > 0)
    on_time_count = sum(1 for item in compared if item['status'] in (Bus.Status.ON_TIME, Bus.Status.ARRIVING))

    return render(request, 'student/available_buses.html', {
        'active_nav': 'find_buses',
        'buses': compared,
        'total_count': len(compared),
        'seats_available_count': seats_available_count,
        'on_time_count': on_time_count,
        'route_obj': route_obj,
        'all_routes': all_routes,
        'stops': stops,
        'pickup': pickup,
        'destination': dest,
        'journey_date': journey_date_str,
        'sort_by': sort_by,
    })


@login_required
@ensure_csrf_cookie
def seat_availability_view(request, bus_id=None):
    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=True)
    stops, pickup, dest = _get_student_stops(request)
    profile = getattr(request.user, 'student_profile', None)
    if request.user.is_student and profile and profile.can_reserve_seats and pickup:
        eligible_items = build_bus_comparison(
            pickup_stop=pickup,
            destination_stop=dest,
            strict_exact_stop=True,
            require_operational=True,
            require_open_trip=True,
        )
        all_buses = [item['bus'] for item in eligible_items]
    elif request.user.is_student:
        all_buses = []
    else:
        all_buses = list(
            Bus.objects.filter(is_active=True)
            .select_related('assigned_route', 'seat_occupancy')
            .order_by('bus_code')
        )

    if bus_id:
        bus = get_object_or_404(Bus.objects.select_related('assigned_route', 'assigned_driver__user'), pk=bus_id)
        if request.user.is_student and bus.id not in [b.id for b in all_buses]:
            messages.error(request, 'This bus does not serve your officially approved pickup location.')
            return redirect('available_buses')
    else:
        bus = all_buses[0] if all_buses else None
    if bus is None:
        if request.user.is_student and (not profile or not profile.can_reserve_seats):
            messages.warning(request, 'Verify your transport fee payment to view eligible buses and reserve seats.')
        else:
            messages.warning(request, 'No eligible buses are currently open for your approved pickup location.')
        return redirect('available_buses' if request.user.is_student else 'student_dashboard')

    bus.generate_seats()
    occ = ensure_occupancy(bus)

    # Group seats by row_number for 2+2 (+ extra rear seat) floor plan
    seats_by_row: dict[int, list] = {}
    for seat in bus.seats.order_by('row_number', 'col_label'):
        seats_by_row.setdefault(seat.row_number, []).append(seat)
    seat_rows = sorted(seats_by_row.items(), key=lambda x: x[0])

    # Default pre-selected seat: first available window seat (matches Stitch CB-104 4A feel)
    default_seat = bus.seats.filter(status='AVAILABLE', seat_type='WINDOW').first() or bus.seats.filter(status='AVAILABLE').first()

    # Check if current student already has an active reservation on this bus
    my_reservation = None
    profile = getattr(request.user, 'student_profile', None)
    journey_date_str = (request.GET.get('date') or timezone.localdate().isoformat()).strip()
    try:
        journey_date = date.fromisoformat(journey_date_str)
    except ValueError:
        journey_date = timezone.localdate()
        journey_date_str = journey_date.isoformat()

    if profile:
        my_reservation = SeatReservation.objects.filter(
            student=profile,
            bus=bus,
            journey_date=journey_date,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        ).select_related('seat').first()
        if my_reservation:
            default_seat = my_reservation.seat
        StudentJourney.objects.create(
            student=profile,
            bus=bus,
            pickup_stop=pickup,
            destination_stop=dest,
            status=StudentJourney.Status.VIEWED,
        )

    # ETA & road/straight-line distance to student's pickup
    loc = get_latest_location(bus)
    payload = serialize_location_payload(bus, loc, pickup) if loc else None
    eta_minutes = payload['eta_minutes'] if payload else None
    eta_clock = None
    if eta_minutes is not None:
        eta_clock = timezone.localtime(timezone.now() + timedelta(minutes=eta_minutes)).strftime('%I:%M %p')

    return render(request, 'student/seat_availability.html', {
        'active_nav': 'seat_availability',
        'bus': bus,
        'all_buses': all_buses,
        'occupancy': occ,
        'seat_rows': seat_rows,
        'default_seat': default_seat,
        'my_reservation': my_reservation,
        'pickup': pickup,
        'destination': dest,
        'stops': stops,
        'journey_date': journey_date_str,
        'today_iso': timezone.localdate().isoformat(),
        'eta_minutes': eta_minutes,
        'eta_clock': eta_clock,
        'distance_info': payload,
        'can_manage_seats': request.user.is_admin_role or (
            request.user.is_driver
            and hasattr(request.user, 'driver_profile')
            and bus.assigned_driver_id == request.user.driver_profile.id
        ),
    })


@login_required
def live_tracking_view(request):
    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=True)
    stops, pickup, dest = _get_student_stops(request)
    route_id = request.GET.get('route')
    selected_bus_id = request.GET.get('bus')

    routes = list(Route.objects.filter(is_active=True).prefetch_related('route_stops__stop'))
    profile = getattr(request.user, 'student_profile', None)
    if request.user.is_student:
        active_route = None
        if not profile or not profile.can_reserve_seats or not pickup:
            compared = []
        else:
            compared = build_bus_comparison(
                pickup_stop=pickup,
                destination_stop=dest,
                sort_by='eta',
                strict_exact_stop=True,
                require_operational=True,
            )
    else:
        if route_id and route_id.isdigit():
            active_route = Route.objects.filter(pk=route_id).first()
        else:
            active_route = None
        compared = build_bus_comparison(
            pickup_stop=pickup,
            route_id=active_route.id if active_route else None,
            sort_by='eta',
        )
        if not compared:
            compared = build_bus_comparison(pickup_stop=pickup, sort_by='eta')

    selected_item = None
    if selected_bus_id and selected_bus_id.isdigit():
        selected_item = next((c for c in compared if c['bus_id'] == int(selected_bus_id)), None)
    if selected_item is None:
        selected_item = next((c for c in compared if c['bus_code'] == 'CB-104'), compared[0] if compared else None)

    # Upcoming stops for the selected bus's route (or active route) with live-computed clock times
    stops_route = active_route or (selected_item['bus'].assigned_route if selected_item else None)
    upcoming_stops = []
    if stops_route:
        base_eta = selected_item['eta_minutes'] if (selected_item and selected_item['eta_minutes'] is not None) else 4
        base_time = timezone.localtime(timezone.now()) + timedelta(minutes=base_eta)
        pickup_offset = 0
        ordered = list(stops_route.ordered_stops())
        if pickup:
            match_rs = next((rs for rs in ordered if rs.stop_id == pickup.id), None)
            if match_rs:
                pickup_offset = match_rs.scheduled_offset_minutes
        for rs in ordered:
            rel_min = rs.scheduled_offset_minutes - pickup_offset
            arrival_str = (base_time + timedelta(minutes=rel_min)).strftime('%I:%M %p')
            upcoming_stops.append({
                'stop': rs.stop,
                'is_pickup': bool(pickup and rs.stop_id == pickup.id),
                'is_destination': bool(dest and rs.stop_id == dest.id),
                'eta_str': arrival_str,
            })

    return render(request, 'student/live_tracking.html', {
        'active_nav': 'live_tracking',
        'routes': routes,
        'active_route': active_route,
        'pickup': pickup,
        'destination': dest,
        'buses': compared,
        'selected_item': selected_item,
        'upcoming_stops': upcoming_stops,
        'is_admin_view': request.user.is_admin_role,
    })


@role_required(User.Role.STUDENT, User.Role.ADMIN)
def student_profile_view(request):
    from accounts.models import PickupChangeRequest
    from accounts.services import submit_pickup_change_request

    profile = getattr(request.user, 'student_profile', None)
    if profile is None and request.user.is_student:
        profile = StudentProfile.objects.create(
            user=request.user,
            student_id=f'STU-{request.user.id:04d}',
        )
    if request.method == 'POST' and profile:
        if request.POST.get('action') == 'request_pickup_change':
            stop_id = request.POST.get('requested_stop')
            reason = request.POST.get('reason', '')
            req_stop = BusStop.objects.filter(pk=stop_id).first() if stop_id and stop_id.isdigit() else None
            if not req_stop:
                messages.error(request, 'Please select a valid pickup location.')
            else:
                try:
                    pcr = submit_pickup_change_request(profile, req_stop, reason=reason)
                    if pcr.fee_difference > 0:
                        messages.info(
                            request,
                            f'Pickup change request submitted ({pcr.previous_stop.name} → {pcr.requested_stop.name}). '
                            f'Additional fee due: INR {pcr.fee_difference}. Pending Head approval.',
                        )
                    else:
                        messages.success(
                            request,
                            f'Pickup change request submitted ({pcr.previous_stop.name} → {pcr.requested_stop.name}). '
                            'Pending Head of Bus Department approval.',
                        )
                except ValidationError as exc:
                    messages.error(request, '; '.join(exc.messages))
            return redirect('student_profile')

        form = StudentProfileUpdateForm(request.POST, instance=profile, user=request.user)
        if form.is_valid():
            new_email = form.cleaned_data['email'].strip().lower()
            email_changed = new_email != (request.user.email or '').strip().lower()
            if email_changed and User.objects.filter(email__iexact=new_email).exclude(pk=request.user.pk).exists():
                form.add_error('email', 'An account with this email address already exists.')
            else:
                form.save()
                request.user.first_name = form.cleaned_data['first_name']
                request.user.last_name = form.cleaned_data['last_name']
                request.user.email = new_email
                request.user.phone = form.cleaned_data['phone']
                request.user.save(update_fields=['first_name', 'last_name', 'email', 'phone'])
                messages.success(request, 'Profile updated successfully.')
                return redirect('student_profile')
    else:
        form = StudentProfileUpdateForm(instance=profile, user=request.user) if profile else None

    change_requests = (
        PickupChangeRequest.objects.filter(student=profile)
        .select_related('previous_stop', 'requested_stop')[:5]
        if profile
        else []
    )
    verified_stops = BusStop.objects.filter(is_active=True, is_verified=True).order_by('name')
    reservations = (
        SeatReservation.objects.filter(student=profile)
        .select_related('bus__assigned_route', 'seat', 'pickup_stop')[:10]
        if profile
        else []
    )
    journeys = (
        StudentJourney.objects.filter(student=profile)
        .select_related('bus__assigned_route', 'pickup_stop', 'destination_stop')[:10]
        if profile
        else []
    )
    return render(request, 'student/profile.html', {
        'active_nav': 'profile',
        'profile': profile,
        'form': form,
        'change_requests': change_requests,
        'verified_stops': verified_stops,
        'reservations': reservations,
        'journeys': journeys,
    })


@role_required(User.Role.STUDENT, User.Role.ADMIN)
def my_bookings_view(request):
    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=False)
    profile = getattr(request.user, 'student_profile', None)
    if request.method == 'POST' and request.POST.get('action') == 'cancel':
        booking_code = (request.POST.get('booking_code') or '').strip().upper()
        reservation = get_object_or_404(SeatReservation, booking_code=booking_code)
        if not request.user.is_admin_role and (not profile or reservation.student_id != profile.id):
            messages.error(request, 'You can only cancel your own bookings.')
            return redirect('my_bookings')
        try:
            cancel_reservation(reservation, actor=request.user, note='Cancelled from My Bookings.')
            messages.success(request, f'Booking {reservation.booking_code} cancelled and seat released.')
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
        return redirect('my_bookings')

    today = timezone.localdate()
    qs = (
        SeatReservation.objects.filter(student=profile)
        .select_related('bus__assigned_route', 'route', 'seat', 'pickup_stop', 'destination_stop')
        .prefetch_related('history')
        if profile
        else SeatReservation.objects.none()
    )
    upcoming = [
        r for r in qs
        if r.status in (SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED) and r.journey_date >= today
    ]
    history = [r for r in qs if r not in upcoming]
    return render(request, 'student/my_bookings.html', {
        'active_nav': 'my_bookings',
        'upcoming_bookings': upcoming,
        'past_bookings': history,
    })


@login_required
def booking_confirmation_view(request, booking_code):
    reservation = get_object_or_404(
        SeatReservation.objects.select_related(
            'student__user', 'bus__assigned_route', 'route', 'seat', 'pickup_stop', 'destination_stop'
        ).prefetch_related('history'),
        booking_code=booking_code.upper(),
    )
    if not request.user.is_admin_role:
        profile = getattr(request.user, 'student_profile', None)
        if not profile or reservation.student_id != profile.id:
            messages.error(request, 'Booking not found.')
            return redirect('my_bookings')

    if request.method == 'POST' and request.POST.get('action') == 'cancel':
        try:
            cancel_reservation(reservation, actor=request.user, note='Cancelled from confirmation page.')
            messages.success(request, f'Booking {reservation.booking_code} cancelled and seat released.')
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
        return redirect('booking_confirmation', booking_code=reservation.booking_code)

    return render(request, 'student/booking_confirmation.html', {
        'active_nav': 'my_bookings',
        'reservation': reservation,
    })
