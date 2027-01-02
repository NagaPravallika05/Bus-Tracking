"""Atomic seat occupancy, reservation confirmation, cancellation & booking history services."""
from datetime import date
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from buses.models import Bus, Seat
from .models import BookingHistory, SeatOccupancy, SeatReservation


def broadcast_seat_update(occupancy: SeatOccupancy):
    """Push updated seat counts to all connected live dashboards via WebSocket."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    bus = occupancy.bus
    payload = {
        'type': 'seat_update',
        'data': {
            'bus_id': bus.id,
            'bus_code': bus.bus_code,
            'route_id': bus.assigned_route_id,
            'total_seats': occupancy.total_seats,
            'occupied_seats': occupancy.occupied_seats,
            'reserved_seats': occupancy.reserved_seats,
            'available_seats': occupancy.available_seats,
            'occupancy_percent': bus.occupancy_percent,
            'status': bus.status,
            'display_status': bus.display_status,
            'status_variant': bus.status_variant,
            'source': occupancy.source,
            'updated_at': occupancy.updated_at.isoformat(),
        },
    }
    async_to_sync(channel_layer.group_send)('transit_live', payload)
    async_to_sync(channel_layer.group_send)(f'bus_{bus.id}', payload)


def ensure_occupancy(bus: Bus) -> SeatOccupancy:
    occ, _ = SeatOccupancy.objects.get_or_create(
        bus=bus,
        defaults={
            'total_seats': bus.total_capacity,
            'occupied_seats': 0,
            'reserved_seats': 0,
        },
    )
    return occ


def _recompute_occupancy(locked_bus: Bus, occ: SeatOccupancy, *, source: str, user=None):
    occ.total_seats = locked_bus.total_capacity
    occ.occupied_seats = locked_bus.seats.filter(status=Seat.SeatStatus.OCCUPIED).count()
    occ.reserved_seats = locked_bus.seats.filter(status=Seat.SeatStatus.RESERVED).count()
    occ.source = source
    if user is not None and user.is_authenticated:
        occ.updated_by = user
    occ.save()

    if locked_bus.status not in (Bus.Status.MAINTENANCE, Bus.Status.OFFLINE):
        if occ.available_seats == 0 and locked_bus.status != Bus.Status.FULL:
            locked_bus.status = Bus.Status.FULL
            locked_bus.save(update_fields=['status', 'updated_at'])
        elif occ.available_seats > 0 and locked_bus.status == Bus.Status.FULL:
            locked_bus.status = Bus.Status.ON_TIME
            locked_bus.save(update_fields=['status', 'updated_at'])


def sync_seats_to_counts(bus: Bus, occupied_seats: int, reserved_seats: int):
    """
    Keep individual Seat floor-plan tiles synchronized with authoritative counts
    when a driver or admin adjusts bulk occupied/reserved numbers.
    Preserves UNAVAILABLE seats where possible.
    """
    bus.generate_seats()
    seats = list(bus.seats.exclude(status=Seat.SeatStatus.UNAVAILABLE).order_by('row_number', 'col_label'))
    for idx, seat in enumerate(seats):
        if idx < occupied_seats:
            target = Seat.SeatStatus.OCCUPIED
        elif idx < occupied_seats + reserved_seats:
            target = Seat.SeatStatus.RESERVED
        else:
            target = Seat.SeatStatus.AVAILABLE
        if seat.status != target:
            seat.status = target
            seat.save(update_fields=['status', 'updated_at'])


def update_bus_occupancy(
    bus: Bus,
    *,
    occupied_seats: int,
    reserved_seats: int | None = None,
    user=None,
    source: str = SeatOccupancy.Source.DRIVER,
    sync_floor_plan: bool = True,
) -> SeatOccupancy:
    """Thread-safe atomic update for bus occupancy preventing races or negative counts."""
    with transaction.atomic():
        locked_bus = Bus.objects.select_for_update().get(pk=bus.pk)
        occ, _ = SeatOccupancy.objects.select_for_update().get_or_create(
            bus=locked_bus,
            defaults={
                'total_seats': locked_bus.total_capacity,
                'occupied_seats': 0,
                'reserved_seats': 0,
            },
        )
        new_reserved = occ.reserved_seats if reserved_seats is None else int(reserved_seats)
        new_occupied = int(occupied_seats)
        total = locked_bus.total_capacity

        if new_occupied < 0 or new_reserved < 0:
            raise ValidationError('Seat counts cannot be negative.')
        if new_occupied + new_reserved > total:
            raise ValidationError(
                f'Occupied ({new_occupied}) + Reserved ({new_reserved}) cannot exceed '
                f'bus capacity ({total}).'
            )

        occ.total_seats = total
        occ.occupied_seats = new_occupied
        occ.reserved_seats = new_reserved
        occ.source = source
        if user is not None and user.is_authenticated:
            occ.updated_by = user
        occ.save()

        if locked_bus.status not in (Bus.Status.MAINTENANCE, Bus.Status.OFFLINE):
            if occ.available_seats == 0 and locked_bus.status != Bus.Status.FULL:
                locked_bus.status = Bus.Status.FULL
                locked_bus.save(update_fields=['status', 'updated_at'])
            elif occ.available_seats > 0 and locked_bus.status == Bus.Status.FULL:
                locked_bus.status = Bus.Status.ON_TIME
                locked_bus.save(update_fields=['status', 'updated_at'])

        if sync_floor_plan:
            sync_seats_to_counts(locked_bus, new_occupied, new_reserved)

        occ.refresh_from_db()
        locked_bus.seat_occupancy = occ
        transaction.on_commit(lambda: broadcast_seat_update(occ))
        return occ


def reserve_individual_seat(
    bus: Bus,
    seat_code: str,
    student_profile,
    pickup_stop=None,
    destination_stop=None,
    trip=None,
    journey_date: date | None = None,
) -> tuple[Seat, SeatOccupancy, SeatReservation]:
    """
    Atomically reserve a specific available seat for a journey date.
    Enforces uniqueness on (bus, seat, journey_date) for PENDING/CONFIRMED bookings,
    logs BookingHistory, and broadcasts occupancy over WebSockets.
    """
    target_date = journey_date or timezone.localdate()
    if target_date < timezone.localdate():
        raise ValidationError('Cannot reserve a seat for a past journey date.')
    if not getattr(student_profile, 'can_reserve_seats', False):
        raise ValidationError(
            'Your transport fee payment must be verified and your transport account activated before reserving a seat.'
        )

    approved_pickup = student_profile.default_pickup_stop
    if approved_pickup is None:
        raise ValidationError('No approved pickup location is assigned to your transport account.')
    if pickup_stop is not None and pickup_stop.id != approved_pickup.id:
        raise ValidationError(
            f'Boarding is only permitted from your approved pickup location ({approved_pickup.name}). '
            'Submit a pickup change request for Head of Bus Department approval.'
        )
    pickup_stop = approved_pickup

    with transaction.atomic():
        locked_bus = Bus.objects.select_for_update(of=('self',)).select_related('assigned_route').get(pk=bus.pk)
        if not locked_bus.is_active or locked_bus.status in (Bus.Status.MAINTENANCE, Bus.Status.OFFLINE):
            raise ValidationError(
                f'{locked_bus.display_label} is currently {locked_bus.get_status_display().lower()} and cannot be booked.'
            )
        if locked_bus.assigned_route is None:
            raise ValidationError(f'{locked_bus.display_label} has no active route assigned.')
        from routes.models import RouteStop
        if not RouteStop.objects.filter(route=locked_bus.assigned_route, stop=approved_pickup).exists():
            raise ValidationError(
                f'{locked_bus.display_label} ({locked_bus.assigned_route.route_code}) does not officially serve '
                f'your approved pickup location ({approved_pickup.name}).'
            )
        if trip is not None:
            from trips.models import Trip
            if trip.bus_id != locked_bus.id or trip.route_id != locked_bus.assigned_route_id:
                raise ValidationError('Selected trip does not match the selected bus and route.')
            if trip.status in (Trip.Status.CANCELLED, Trip.Status.COMPLETED):
                raise ValidationError(f'This trip is {trip.get_status_display().lower()} and closed for reservations.')
        occ, _ = SeatOccupancy.objects.select_for_update().get_or_create(
            bus=locked_bus,
            defaults={'total_seats': locked_bus.total_capacity},
        )
        try:
            seat = Seat.objects.select_for_update().get(
                bus=locked_bus,
                seat_code=seat_code.upper(),
            )
        except Seat.DoesNotExist:
            raise ValidationError(f'Seat {seat_code} does not exist on {locked_bus.bus_code}.')

        if seat.status == Seat.SeatStatus.UNAVAILABLE:
            raise ValidationError(f'Seat {seat.seat_code} is unavailable for booking.')
        if seat.status != Seat.SeatStatus.AVAILABLE:
            raise ValidationError(f'Seat {seat.seat_code} is already occupied or reserved.')

        # Check database uniqueness explicitly before inserting
        if SeatReservation.objects.filter(
            bus=locked_bus,
            seat=seat,
            journey_date=target_date,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        ).exists():
            raise ValidationError(f'Seat {seat.seat_code} is already booked for {target_date}.')

        # Release any prior active booking by the SAME student on this bus & journey date
        previous_reservations = list(
            SeatReservation.objects.select_for_update(of=('self',))
            .filter(
                student=student_profile,
                bus=locked_bus,
                journey_date=target_date,
                status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
            )
            .select_related('seat')
        )
        for prev in previous_reservations:
            prev.status = SeatReservation.Status.CANCELLED
            prev.cancelled_at = timezone.now()
            prev.save(update_fields=['status', 'cancelled_at', 'updated_at'])
            BookingHistory.objects.create(
                reservation=prev,
                action=BookingHistory.Action.CANCELLED,
                actor=student_profile.user,
                note=f'Automatically replaced by seat {seat.seat_code}.',
            )
            if prev.seat.status == Seat.SeatStatus.RESERVED:
                prev.seat.status = Seat.SeatStatus.AVAILABLE
                prev.seat.save(update_fields=['status', 'updated_at'])

        seat.status = Seat.SeatStatus.RESERVED
        seat.save(update_fields=['status', 'updated_at'])

        try:
            reservation = SeatReservation.objects.create(
                student=student_profile,
                bus=locked_bus,
                route=locked_bus.assigned_route,
                trip=trip,
                seat=seat,
                pickup_stop=pickup_stop,
                destination_stop=destination_stop,
                journey_date=target_date,
                status=SeatReservation.Status.CONFIRMED,
            )
        except IntegrityError:
            raise ValidationError(f'Seat {seat.seat_code} was just reserved by another student.')

        BookingHistory.objects.create(
            reservation=reservation,
            action=BookingHistory.Action.CREATED,
            actor=student_profile.user,
            note=f'Seat {seat.seat_code} requested on {locked_bus.bus_code} for {target_date}.',
        )
        BookingHistory.objects.create(
            reservation=reservation,
            action=BookingHistory.Action.CONFIRMED,
            actor=student_profile.user,
            note=f'Booking {reservation.booking_code} confirmed.',
        )

        _recompute_occupancy(locked_bus, occ, source=SeatOccupancy.Source.RESERVATION, user=student_profile.user)
        locked_bus.seat_occupancy = occ
        transaction.on_commit(lambda: broadcast_seat_update(occ))
        return seat, occ, reservation


def cancel_reservation(reservation: SeatReservation, actor, note: str = '') -> tuple[SeatReservation, SeatOccupancy]:
    """Cancel a confirmed/pending booking atomically and release its seat back to AVAILABLE."""
    with transaction.atomic():
        locked_res = SeatReservation.objects.select_for_update(of=('self',)).select_related('bus', 'seat').get(pk=reservation.pk)
        if not locked_res.is_cancellable:
            raise ValidationError(f'Booking {locked_res.booking_code} cannot be cancelled (status: {locked_res.get_status_display()}).')

        locked_bus = Bus.objects.select_for_update().get(pk=locked_res.bus_id)
        occ, _ = SeatOccupancy.objects.select_for_update().get_or_create(
            bus=locked_bus,
            defaults={'total_seats': locked_bus.total_capacity},
        )
        locked_seat = Seat.objects.select_for_update().get(pk=locked_res.seat_id)

        locked_res.status = SeatReservation.Status.CANCELLED
        locked_res.cancelled_at = timezone.now()
        locked_res.save(update_fields=['status', 'cancelled_at', 'updated_at'])

        # Only release if no other active booking holds this seat
        still_held = SeatReservation.objects.filter(
            bus=locked_bus,
            seat=locked_seat,
            status__in=[SeatReservation.Status.PENDING, SeatReservation.Status.CONFIRMED],
        ).exists()
        if not still_held and locked_seat.status == Seat.SeatStatus.RESERVED:
            locked_seat.status = Seat.SeatStatus.AVAILABLE
            locked_seat.save(update_fields=['status', 'updated_at'])

        BookingHistory.objects.create(
            reservation=locked_res,
            action=BookingHistory.Action.CANCELLED,
            actor=actor,
            note=note or 'Cancelled by student.',
        )

        _recompute_occupancy(locked_bus, occ, source=SeatOccupancy.Source.RESERVATION, user=actor)
        locked_bus.seat_occupancy = occ
        transaction.on_commit(lambda: broadcast_seat_update(occ))
        return locked_res, occ


def toggle_individual_seat(bus: Bus, seat_code: str, new_status: str, user=None):
    """Allow driver/admin to mark a specific seat available, occupied, reserved, or unavailable."""
    if new_status not in dict(Seat.SeatStatus.choices):
        raise ValidationError('Invalid seat status.')
    with transaction.atomic():
        locked_bus = Bus.objects.select_for_update().get(pk=bus.pk)
        occ, _ = SeatOccupancy.objects.select_for_update().get_or_create(
            bus=locked_bus,
            defaults={'total_seats': locked_bus.total_capacity},
        )
        try:
            seat = Seat.objects.select_for_update().get(
                bus=locked_bus,
                seat_code=seat_code.upper(),
            )
        except Seat.DoesNotExist:
            raise ValidationError(f'Seat {seat_code} not found on {locked_bus.bus_code}.')

        seat.status = new_status
        seat.save(update_fields=['status', 'updated_at'])

        source = SeatOccupancy.Source.ADMIN if (user and user.is_admin_role) else SeatOccupancy.Source.DRIVER
        _recompute_occupancy(locked_bus, occ, source=source, user=user)
        locked_bus.seat_occupancy = occ
        transaction.on_commit(lambda: broadcast_seat_update(occ))
        return seat, occ
