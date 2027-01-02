"""Admin Console views matching Stitch Admin Dashboard + full CRUD management."""
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render

from accounts.models import DriverProfile, StudentProfile, User
from accounts.permissions import role_required
from buses.models import Bus
from routes.models import BusStop, Route, RouteStop
from seats.models import SeatOccupancy
from seats.services import ensure_occupancy, update_bus_occupancy
from tracking.services import get_latest_location
from trips.models import Trip
from .forms import BusForm, BusStopForm, DriverCreateForm, RouteForm, RouteStopForm, TripForm


@role_required(User.Role.ADMIN)
def admin_overview(request):
    from accounts.demo import DEMO_EMAIL_DOMAIN, ensure_demo_data_fresh, is_demo_head
    from seats.models import SeatReservation
    if is_demo_head(request.user):
        ensure_demo_data_fresh(refresh_gps=True)
        student_count = StudentProfile.objects.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}').count()
        driver_qs = DriverProfile.objects.select_related('user').filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}')
        reservation_count = SeatReservation.objects.filter(
            student__user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}',
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        ).count()
    else:
        student_count = StudentProfile.objects.count()
        driver_qs = DriverProfile.objects.select_related('user').all()
        reservation_count = SeatReservation.objects.filter(
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED]
        ).count()
    driver_count = driver_qs.count()
    buses = list(
        Bus.objects.select_related('assigned_route', 'assigned_driver__user', 'seat_occupancy')
        .order_by('bus_code')
    )
    total_buses = len(buses)
    inactive_buses = sum(1 for b in buses if not b.is_active or b.status == Bus.Status.OFFLINE)
    maintenance_buses = sum(1 for b in buses if b.status == Bus.Status.MAINTENANCE)
    active_buses = sum(
        1 for b in buses if b.is_active and b.status in (Bus.Status.ON_TIME, Bus.Status.ARRIVING, Bus.Status.DELAYED, Bus.Status.FULL)
    )
    active_pct = round((active_buses / total_buses) * 100) if total_buses else 0

    routes = list(Route.objects.filter(is_active=True).prefetch_related('buses__seat_occupancy', 'route_stops'))
    total_routes = len(routes)
    total_stops = BusStop.objects.filter(is_active=True).count()

    route_occupancy = []
    for route in routes:
        r_buses = list(route.buses.filter(is_active=True))
        cap = sum(b.total_capacity for b in r_buses)
        used = sum(b.occupied_seats + b.reserved_seats for b in r_buses)
        pct = min(100, round((used / cap) * 100)) if cap else 0
        bar_class = 'bg-light-error' if pct >= 90 else ('bg-success' if pct < 70 else 'bg-light-primary')
        route_occupancy.append({
            'route': route,
            'used': used,
            'cap': cap,
            'pct': pct,
            'bar_class': bar_class,
        })

    return render(request, 'admin_panel/overview.html', {
        'active_nav': 'overview',
        'student_count': student_count,
        'driver_count': driver_count,
        'reservation_count': reservation_count,
        'total_buses': total_buses,
        'inactive_buses': inactive_buses,
        'maintenance_buses': maintenance_buses,
        'active_buses': active_buses,
        'active_pct': active_pct,
        'total_routes': total_routes,
        'total_stops': total_stops,
        'route_occupancy': route_occupancy,
        'fleet_buses': buses[:10],
        'drivers': driver_qs,
    })


@role_required(User.Role.ADMIN)
def admin_students(request):
    from accounts.demo import DEMO_EMAIL_DOMAIN, is_demo_head
    query = (request.GET.get('q') or '').strip()
    students = StudentProfile.objects.select_related(
        'user', 'default_pickup_stop', 'default_destination_stop'
    )
    if is_demo_head(request.user):
        students = students.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}')
    if query:
        students = students.filter(student_id__icontains=query) | students.filter(user__first_name__icontains=query) | students.filter(user__last_name__icontains=query)
        if is_demo_head(request.user):
            students = students.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}')
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'toggle_active':
            student = get_object_or_404(StudentProfile, pk=request.POST.get('student_id'))
            student.user.is_active = not student.user.is_active
            student.user.save(update_fields=['is_active'])
            state_str = 'activated' if student.user.is_active else 'deactivated'
            messages.success(request, f'Student {student.student_id} {state_str}.')
            return redirect('admin_students')
        if action == 'delete':
            student = get_object_or_404(StudentProfile, pk=request.POST.get('student_id'))
            student.user.delete()
            messages.success(request, 'Student record removed.')
            return redirect('admin_students')
    return render(request, 'admin_panel/students.html', {
        'active_nav': 'students',
        'students': students,
        'query': query,
    })


@role_required(User.Role.ADMIN)
def admin_buses(request):
    bus_form = BusForm()
    driver_form = DriverCreateForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_bus':
            bus_id = request.POST.get('bus_id')
            instance = Bus.objects.filter(pk=bus_id).first() if bus_id else None
            bus_form = BusForm(request.POST, instance=instance)
            if bus_form.is_valid():
                bus = bus_form.save()
                bus.generate_seats()
                ensure_occupancy(bus)
                messages.success(request, f'Bus {bus.bus_code} saved.')
                return redirect('admin_buses')
            messages.error(request, 'Please fix the errors in the bus form.')
        elif action == 'delete_bus':
            bus = get_object_or_404(Bus, pk=request.POST.get('bus_id'))
            code = bus.bus_code
            bus.delete()
            messages.success(request, f'Bus {code} deleted.')
            return redirect('admin_buses')
        elif action == 'toggle_bus_active':
            bus = get_object_or_404(Bus, pk=request.POST.get('bus_id'))
            bus.is_active = not bus.is_active
            bus.save(update_fields=['is_active', 'updated_at'])
            messages.success(request, f'Bus {bus.bus_code} {"activated" if bus.is_active else "deactivated"}.')
            return redirect('admin_buses')
        elif action == 'assign_driver':
            bus = get_object_or_404(Bus, pk=request.POST.get('bus_id'))
            driver_id = request.POST.get('driver_id')
            if driver_id:
                driver = get_object_or_404(DriverProfile, pk=driver_id)
                # Clear driver from any previous bus (OneToOne constraint)
                Bus.objects.filter(assigned_driver=driver).exclude(pk=bus.pk).update(assigned_driver=None)
                bus.assigned_driver = driver
                bus.save(update_fields=['assigned_driver', 'updated_at'])
                messages.success(request, f'{driver.user.display_name} assigned to {bus.bus_code}.')
            else:
                bus.assigned_driver = None
                bus.save(update_fields=['assigned_driver', 'updated_at'])
                messages.info(request, f'Driver unassigned from {bus.bus_code}.')
            return redirect('admin_buses')
        elif action == 'update_occupancy':
            bus = get_object_or_404(Bus, pk=request.POST.get('bus_id'))
            try:
                occ = int(request.POST.get('occupied_seats', bus.occupied_seats))
                res = int(request.POST.get('reserved_seats', bus.reserved_seats))
                update_bus_occupancy(bus, occupied_seats=occ, reserved_seats=res, user=request.user, source=SeatOccupancy.Source.ADMIN)
                messages.success(request, f'Occupancy updated for {bus.bus_code}.')
            except Exception as exc:
                messages.error(request, str(exc))
            return redirect('admin_buses')
        elif action == 'add_driver':
            driver_form = DriverCreateForm(request.POST)
            if driver_form.is_valid():
                cd = driver_form.cleaned_data
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=cd['username'],
                        email=cd['email'],
                        first_name=cd['first_name'],
                        last_name=cd['last_name'],
                        phone=cd['phone'],
                        password=cd['password'],
                        role=User.Role.DRIVER,
                    )
                    DriverProfile.objects.create(
                        user=user,
                        employee_id=cd['employee_id'].upper(),
                        license_number=cd['license_number'].upper(),
                        experience_years=cd['experience_years'],
                    )
                messages.success(request, f'Driver {user.display_name} added.')
                return redirect('admin_buses')
            messages.error(request, 'Please fix the errors in the driver form.')
        elif action == 'toggle_driver_active':
            driver = get_object_or_404(DriverProfile, pk=request.POST.get('driver_id'))
            driver.user.is_active = not driver.user.is_active
            driver.user.save(update_fields=['is_active'])
            driver.is_available = driver.user.is_active
            driver.save(update_fields=['is_available'])
            state_str = 'activated' if driver.user.is_active else 'deactivated'
            messages.success(request, f'Driver {driver.user.display_name} {state_str}.')
            return redirect('admin_buses')

    q_bus = (request.GET.get('q') or '').strip()
    area_filter = (request.GET.get('area') or '').strip()
    buses = Bus.objects.select_related('assigned_route', 'assigned_driver__user', 'seat_occupancy').order_by('bus_number', 'bus_code')
    if q_bus:
        if q_bus.isdigit():
            buses = buses.filter(bus_number=int(q_bus))
        else:
            buses = buses.filter(bus_code__icontains=q_bus) | buses.filter(name__icontains=q_bus) | buses.filter(assigned_area__icontains=q_bus)
    if area_filter:
        buses = buses.filter(assigned_area__icontains=area_filter)
    from accounts.demo import DEMO_EMAIL_DOMAIN, is_demo_head
    drivers = DriverProfile.objects.select_related('user').order_by('employee_id')
    if is_demo_head(request.user):
        drivers = drivers.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}')
    routes = Route.objects.order_by('route_code')
    edit_bus = Bus.objects.filter(pk=request.GET.get('edit')).first() if request.GET.get('edit') else None
    if edit_bus:
        bus_form = BusForm(instance=edit_bus)

    return render(request, 'admin_panel/buses.html', {
        'active_nav': 'buses',
        'buses': buses,
        'drivers': drivers,
        'routes': routes,
        'bus_form': bus_form,
        'driver_form': driver_form,
        'edit_bus': edit_bus,
        'q_bus': q_bus,
        'area_filter': area_filter,
    })


@role_required(User.Role.ADMIN)
def admin_routes(request):
    route_form = RouteForm()
    stop_form = BusStopForm()
    route_stop_form = RouteStopForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_route':
            route_form = RouteForm(request.POST)
            if route_form.is_valid():
                r = route_form.save()
                messages.success(request, f'Route {r.route_code} created.')
                return redirect('admin_routes')
        elif action == 'delete_route':
            r = get_object_or_404(Route, pk=request.POST.get('route_id'))
            code = r.route_code
            r.delete()
            messages.success(request, f'Route {code} deleted.')
            return redirect('admin_routes')
        elif action == 'add_stop':
            stop_form = BusStopForm(request.POST)
            if stop_form.is_valid():
                s = stop_form.save()
                messages.success(request, f'Stop "{s.name}" created.')
                return redirect('admin_routes')
        elif action == 'delete_stop':
            s = get_object_or_404(BusStop, pk=request.POST.get('stop_id'))
            s.delete()
            messages.success(request, 'Stop deleted.')
            return redirect('admin_routes')
        elif action == 'link_stop':
            route_stop_form = RouteStopForm(request.POST)
            if route_stop_form.is_valid():
                rs = route_stop_form.save()
                rs.route.invalidate_geometry_cache()
                messages.success(request, 'Stop added to route sequence. Road geometry will refresh on map view.')
                return redirect('admin_routes')
        elif action == 'unlink_stop':
            rs = get_object_or_404(RouteStop, pk=request.POST.get('route_stop_id'))
            route = rs.route
            rs.delete()
            route.invalidate_geometry_cache()
            messages.success(request, 'Stop removed from route.')
            return redirect('admin_routes')
        elif action == 'toggle_stop_verified':
            s = get_object_or_404(BusStop, pk=request.POST.get('stop_id'))
            s.is_verified = not s.is_verified
            s.save(update_fields=['is_verified'])
            messages.success(request, f'Stop "{s.name}" marked {"verified" if s.is_verified else "unverified"}.')
            return redirect('admin_routes')
        elif action == 'toggle_stop_active':
            s = get_object_or_404(BusStop, pk=request.POST.get('stop_id'))
            s.is_active = not s.is_active
            s.save(update_fields=['is_active'])
            messages.success(request, f'Stop "{s.name}" {"activated" if s.is_active else "deactivated"}.')
            return redirect('admin_routes')
        elif action == 'toggle_route_active':
            r = get_object_or_404(Route, pk=request.POST.get('route_id'))
            r.is_active = not r.is_active
            r.save(update_fields=['is_active', 'updated_at'])
            messages.success(request, f'Route {r.route_code} {"activated" if r.is_active else "deactivated"}.')
            return redirect('admin_routes')
        elif action == 'verify_route_geometry':
            from tracking.services import fetch_route_road_geometry
            r = get_object_or_404(Route, pk=request.POST.get('route_id'))
            r.invalidate_geometry_cache()
            pts, src = fetch_route_road_geometry(r)
            if src == 'road':
                messages.success(
                    request,
                    f'Verified road connectivity for {r.route_code}: {r.estimated_distance_km} km (~{r.estimated_duration_min} min).',
                )
            else:
                messages.warning(request, f'Could not fetch road routing for {r.route_code} (source: {src}).')
            return redirect('admin_routes')
        elif action == 'move_stop':
            rs = get_object_or_404(RouteStop, pk=request.POST.get('route_stop_id'))
            direction = request.POST.get('direction')
            ordered = list(RouteStop.objects.filter(route=rs.route).order_by('sequence_order'))
            idx = next((i for i, x in enumerate(ordered) if x.id == rs.id), None)
            if idx is not None:
                swap_idx = idx - 1 if direction == 'up' else idx + 1
                if 0 <= swap_idx < len(ordered):
                    other = ordered[swap_idx]
                    with transaction.atomic():
                        temp_seq = 99999
                        a_seq, b_seq = rs.sequence_order, other.sequence_order
                        rs.sequence_order = temp_seq
                        rs.save(update_fields=['sequence_order'])
                        other.sequence_order = a_seq
                        other.save(update_fields=['sequence_order'])
                        rs.sequence_order = b_seq
                        rs.save(update_fields=['sequence_order'])
                    rs.route.invalidate_geometry_cache()
            return redirect('admin_routes')

    routes = Route.objects.prefetch_related('route_stops__stop', 'buses').order_by('route_code')
    stops = BusStop.objects.order_by('code')
    return render(request, 'admin_panel/routes.html', {
        'active_nav': 'routes',
        'routes': routes,
        'stops': stops,
        'route_form': route_form,
        'stop_form': stop_form,
        'route_stop_form': route_stop_form,
    })


@role_required(User.Role.ADMIN)
def admin_schedules(request):
    form = TripForm()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_trip':
            form = TripForm(request.POST)
            if form.is_valid():
                t = form.save()
                messages.success(request, f'Schedule created for {t.bus.bus_code}.')
                return redirect('admin_schedules')
        elif action == 'delete_trip':
            t = get_object_or_404(Trip, pk=request.POST.get('trip_id'))
            t.delete()
            messages.success(request, 'Scheduled trip deleted.')
            return redirect('admin_schedules')
    trips = Trip.objects.select_related('bus', 'route', 'driver__user').order_by('scheduled_start')
    return render(request, 'admin_panel/schedules.html', {
        'active_nav': 'schedules',
        'trips': trips,
        'form': form,
    })


@role_required(User.Role.ADMIN)
def admin_tracking(request):
    routes = Route.objects.filter(is_active=True).prefetch_related('route_stops__stop')
    buses = Bus.objects.filter(is_active=True).select_related('assigned_route', 'assigned_driver__user', 'seat_occupancy')
    bus_items = []
    for bus in buses:
        loc = get_latest_location(bus)
        active_trip = Trip.objects.filter(
            bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.PAUSED, Trip.Status.DELAYED]
        ).first()
        bus_items.append({
            'bus': bus,
            'loc': loc,
            'active_trip': active_trip,
            'trip_status': active_trip.status if active_trip else 'DISCONNECTED',
            'freshness': loc.freshness if loc else 'offline',
            'is_simulated': loc.is_simulated if loc else False,
        })
    return render(request, 'admin_panel/tracking.html', {
        'active_nav': 'live_tracking',
        'routes': routes,
        'bus_items': bus_items,
    })


@role_required(User.Role.ADMIN)
def admin_reports(request):
    routes = Route.objects.prefetch_related('buses__seat_occupancy')
    report_rows = []
    total_cap = 0
    total_occ = 0
    total_res = 0
    for route in routes:
        r_buses = list(route.buses.all())
        cap = sum(b.total_capacity for b in r_buses)
        occ = sum(b.occupied_seats for b in r_buses)
        res = sum(b.reserved_seats for b in r_buses)
        avail = max(0, cap - occ - res)
        util = round(((occ + res) / cap) * 100) if cap else 0
        total_cap += cap
        total_occ += occ
        total_res += res
        report_rows.append({
            'route': route,
            'bus_count': len(r_buses),
            'capacity': cap,
            'occupied': occ,
            'reserved': res,
            'available': avail,
            'utilization': util,
        })
    overall_util = round(((total_occ + total_res) / total_cap) * 100) if total_cap else 0
    trip_counts = {
        status: Trip.objects.filter(status=status).count()
        for status, _ in Trip.Status.choices
    }
    from accounts.demo import DEMO_EMAIL_DOMAIN, is_demo_head
    if is_demo_head(request.user):
        total_students = StudentProfile.objects.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}').count()
        total_drivers = DriverProfile.objects.filter(user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}').count()
    else:
        total_students = StudentProfile.objects.count()
        total_drivers = DriverProfile.objects.count()
    return render(request, 'admin_panel/reports.html', {
        'active_nav': 'reports',
        'report_rows': report_rows,
        'total_cap': total_cap,
        'total_occ': total_occ,
        'total_res': total_res,
        'total_avail': max(0, total_cap - total_occ - total_res),
        'overall_util': overall_util,
        'trip_counts': trip_counts,
        'total_students': total_students,
        'total_drivers': total_drivers,
    })


@role_required(User.Role.ADMIN)
def admin_settings(request):
    from django.conf import settings
    from routes.models import TransitConfig

    cfg = TransitConfig.get_solo()
    if request.method == 'POST':
        try:
            name = (request.POST.get('college_name') or '').strip()
            lat = float(request.POST.get('college_latitude'))
            lng = float(request.POST.get('college_longitude'))
            radius = float(request.POST.get('pickup_match_radius_km', cfg.pickup_match_radius_km))
            if not name:
                raise ValueError('College destination name is required.')
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise ValueError('Latitude/longitude out of valid bounds.')
            if radius <= 0 or radius > 50:
                raise ValueError('Match radius must be between 0.1 and 50 km.')
            cfg.college_name = name
            cfg.college_latitude = round(lat, 6)
            cfg.college_longitude = round(lng, 6)
            cfg.pickup_match_radius_km = round(radius, 2)
            cfg.save()
            messages.success(request, 'College destination and regional map settings saved.')
            return redirect('admin_settings')
        except (TypeError, ValueError) as exc:
            messages.error(request, f'Could not save settings: {exc}')

    db_engine = settings.DATABASES['default']['ENGINE'].split('.')[-1]
    return render(request, 'admin_panel/settings.html', {
        'active_nav': 'settings',
        'cfg': cfg,
        'db_engine': db_engine,
        'channel_backend': settings.CHANNEL_LAYERS['default']['BACKEND'].split('.')[-1],
        'gps_stale_seconds': settings.GPS_STALE_SECONDS,
        'gps_offline_seconds': settings.GPS_OFFLINE_SECONDS,
        'default_speed_kmh': settings.DEFAULT_BUS_SPEED_KMH,
        'osm_tile_url': settings.MAP_TILE_URL,
    })


@role_required(User.Role.ADMIN)
def admin_bookings(request):
    from django.core.exceptions import ValidationError
    from seats.models import SeatReservation
    from seats.services import cancel_reservation

    if request.method == 'POST' and request.POST.get('action') == 'cancel':
        code = (request.POST.get('booking_code') or '').strip().upper()
        reservation = get_object_or_404(SeatReservation, booking_code=code)
        try:
            cancel_reservation(
                reservation,
                actor=request.user,
                note='Cancelled by Head of Bus Department.',
            )
            messages.success(request, f'Booking {reservation.booking_code} cancelled and seat released.')
        except ValidationError as exc:
            messages.error(request, '; '.join(exc.messages))
        return redirect('admin_bookings')

    from accounts.demo import DEMO_EMAIL_DOMAIN, is_demo_head
    status_filter = (request.GET.get('status') or '').strip().upper()
    reservations = SeatReservation.objects.select_related(
        'student__user', 'bus', 'route', 'seat', 'pickup_stop', 'destination_stop'
    )
    if is_demo_head(request.user):
        reservations = reservations.filter(student__user__email__iendswith=f'@{DEMO_EMAIL_DOMAIN}')
    if status_filter in dict(SeatReservation.Status.choices):
        reservations = reservations.filter(status=status_filter)

    return render(request, 'admin_panel/bookings.html', {
        'active_nav': 'bookings',
        'reservations': reservations[:150],
        'status_filter': status_filter,
        'status_choices': SeatReservation.Status.choices,
    })
