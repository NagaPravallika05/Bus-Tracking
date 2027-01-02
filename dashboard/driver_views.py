"""Mobile-first Driver Portal views: trip lifecycle, GPS sharing, occupancy, reservations & history."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.models import User
from accounts.permissions import role_required
from seats.models import SeatOccupancy, SeatReservation
from seats.services import ensure_occupancy, update_bus_occupancy
from tracking.services import get_latest_location
from trips.models import Trip


@role_required(User.Role.DRIVER, User.Role.ADMIN)
@ensure_csrf_cookie
def driver_dashboard(request):
    from accounts.demo import ensure_demo_data_fresh, is_demo_user
    if is_demo_user(request.user):
        ensure_demo_data_fresh(refresh_gps=True)
    driver_profile = getattr(request.user, 'driver_profile', None)
    bus = getattr(driver_profile, 'assigned_bus', None) if driver_profile else None
    if bus is None and request.user.is_admin_role:
        from buses.models import Bus
        bus = Bus.objects.select_related('assigned_route', 'seat_occupancy').first()

    occ = ensure_occupancy(bus) if bus else None
    active_trip = (
        Trip.objects.filter(bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.DELAYED]).first()
        if bus
        else None
    )
    latest_loc = get_latest_location(bus) if bus else None
    route_stops = list(bus.assigned_route.ordered_stops()) if (bus and bus.assigned_route) else []

    today = timezone.localdate()
    upcoming_reservations = (
        SeatReservation.objects.filter(
            bus=bus,
            journey_date__gte=today,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        )
        .select_related('student__user', 'seat', 'pickup_stop')
        .order_by('journey_date', 'seat__row_number', 'seat__col_label')[:30]
        if bus
        else []
    )
    trip_history = (
        Trip.objects.filter(driver=driver_profile)
        .select_related('bus', 'route')
        .order_by('-actual_start', '-created_at')[:15]
        if driver_profile
        else Trip.objects.filter(bus=bus).select_related('bus', 'route').order_by('-actual_start', '-created_at')[:15]
        if bus
        else []
    )

    if request.method == 'POST' and bus:
        action = request.POST.get('action')
        if action == 'update_seats':
            try:
                occupied = int(request.POST.get('occupied_seats', occ.occupied_seats))
                reserved = int(request.POST.get('reserved_seats', occ.reserved_seats))
                update_bus_occupancy(
                    bus,
                    occupied_seats=occupied,
                    reserved_seats=reserved,
                    user=request.user,
                    source=SeatOccupancy.Source.DRIVER,
                )
                messages.success(request, 'Seat occupancy updated and synced live.')
            except (ValueError, ValidationError) as exc:
                messages.error(request, str(exc))
            return redirect('driver_dashboard')

    return render(request, 'driver/dashboard.html', {
        'driver_profile': driver_profile,
        'bus': bus,
        'occupancy': occ,
        'active_trip': active_trip,
        'latest_loc': latest_loc,
        'upcoming_reservations': upcoming_reservations,
        'trip_history': trip_history,
        'route_stops': [
            {
                'name': rs.stop.name,
                'label': rs.stop.label,
                'lat': float(rs.stop.latitude),
                'lng': float(rs.stop.longitude),
                'offset_min': rs.scheduled_offset_minutes,
            }
            for rs in route_stops
        ],
    })
