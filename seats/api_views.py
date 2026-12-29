from datetime import date
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAssignedDriverOrAdmin, IsStudentRole
from buses.models import Bus
from routes.models import BusStop
from trips.models import StudentJourney, Trip
from .models import SeatOccupancy, SeatReservation
from .serializers import SeatOccupancySerializer, SeatReservationSerializer
from .services import (
    cancel_reservation,
    reserve_individual_seat,
    toggle_individual_seat,
    update_bus_occupancy,
)


class BusOccupancyAPIView(APIView):
    """GET seat counts (any auth user) or PATCH/POST occupancy (assigned driver/admin)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, bus_id):
        bus = get_object_or_404(Bus, pk=bus_id)
        occ, _ = SeatOccupancy.objects.get_or_create(
            bus=bus,
            defaults={'total_seats': bus.total_capacity},
        )
        return Response({'ok': True, 'occupancy': SeatOccupancySerializer(occ).data})

    def post(self, request, bus_id):
        return self._update(request, bus_id)

    def patch(self, request, bus_id):
        return self._update(request, bus_id)

    def _update(self, request, bus_id):
        bus = get_object_or_404(Bus, pk=bus_id)
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            occupied = int(request.data.get('occupied_seats', bus.occupied_seats))
            reserved_raw = request.data.get('reserved_seats')
            reserved = int(reserved_raw) if reserved_raw is not None else None
        except (TypeError, ValueError):
            return Response(
                {'ok': False, 'error': 'Seat counts must be valid integers.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        source = (
            SeatOccupancy.Source.ADMIN
            if request.user.is_admin_role
            else SeatOccupancy.Source.DRIVER
        )
        try:
            occ = update_bus_occupancy(
                bus,
                occupied_seats=occupied,
                reserved_seats=reserved,
                user=request.user,
                source=source,
            )
        except ValidationError as exc:
            return Response(
                {'ok': False, 'error': '; '.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            'ok': True,
            'occupancy': SeatOccupancySerializer(occ).data,
            'bus_status': bus.display_status,
        })


class ReserveSeatAPIView(APIView):
    """Allow an authenticated student to select/reserve an available seat atomically."""

    permission_classes = [IsStudentRole]

    def post(self, request, bus_id):
        bus = get_object_or_404(Bus, pk=bus_id)
        seat_code = (request.data.get('seat_code') or '').strip().upper()
        if not seat_code:
            return Response(
                {'ok': False, 'error': 'Please select a seat first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        student_profile = getattr(request.user, 'student_profile', None)
        if student_profile is None:
            return Response(
                {'ok': False, 'error': 'Student profile not found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        pickup_id = request.data.get('pickup_stop_id')
        dest_id = request.data.get('destination_stop_id')
        pickup_stop = (
            BusStop.objects.filter(pk=pickup_id).first()
            if pickup_id
            else student_profile.default_pickup_stop
        )
        dest_stop = (
            BusStop.objects.filter(pk=dest_id).first()
            if dest_id
            else student_profile.default_destination_stop
        )
        journey_date_raw = (request.data.get('journey_date') or '').strip()
        try:
            journey_date = date.fromisoformat(journey_date_raw) if journey_date_raw else timezone.localdate()
        except ValueError:
            return Response(
                {'ok': False, 'error': 'Invalid journey date format (use YYYY-MM-DD).'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        active_trip = Trip.objects.filter(
            bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.DELAYED]
        ).first()
        try:
            seat, occ, reservation = reserve_individual_seat(
                bus,
                seat_code,
                student_profile,
                pickup_stop=pickup_stop,
                destination_stop=dest_stop,
                trip=active_trip,
                journey_date=journey_date,
            )
        except ValidationError as exc:
            return Response(
                {'ok': False, 'error': '; '.join(exc.messages)},
                status=status.HTTP_409_CONFLICT,
            )

        # Log journey
        StudentJourney.objects.create(
            student=student_profile,
            bus=bus,
            trip=active_trip,
            pickup_stop=pickup_stop,
            destination_stop=dest_stop,
            seat_code=seat.seat_code,
            status=StudentJourney.Status.SELECTED,
        )

        return Response({
            'ok': True,
            'message': f'Booking {reservation.booking_code} confirmed — Seat {seat.seat_code} on Bus {bus.bus_code}.',
            'confirmation_url': f'/bookings/{reservation.booking_code}/',
            'reservation': SeatReservationSerializer(reservation).data,
            'occupancy': SeatOccupancySerializer(occ).data,
        })


class MyReservationsAPIView(APIView):
    """List the authenticated student's bookings & history."""

    permission_classes = [IsStudentRole]

    def get(self, request):
        student_profile = getattr(request.user, 'student_profile', None)
        if not student_profile:
            return Response({'ok': True, 'reservations': []})
        qs = (
            SeatReservation.objects.filter(student=student_profile)
            .select_related('bus', 'route', 'seat', 'pickup_stop', 'destination_stop')
            .prefetch_related('history')
        )
        return Response({'ok': True, 'reservations': SeatReservationSerializer(qs, many=True).data})


class CancelReservationAPIView(APIView):
    """Cancel a booking belonging to the student (or by admin) and release the seat."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, booking_code):
        reservation = get_object_or_404(SeatReservation, booking_code=booking_code.upper())
        if not request.user.is_admin_role:
            sp = getattr(request.user, 'student_profile', None)
            if not sp or reservation.student_id != sp.id:
                return Response(
                    {'ok': False, 'error': 'You can only cancel your own bookings.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        try:
            updated, occ = cancel_reservation(
                reservation,
                actor=request.user,
                note=(request.data.get('reason') or 'Cancelled by user.'),
            )
        except ValidationError as exc:
            return Response(
                {'ok': False, 'error': '; '.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            'ok': True,
            'message': f'Booking {updated.booking_code} cancelled and seat released.',
            'reservation': SeatReservationSerializer(updated).data,
            'occupancy': SeatOccupancySerializer(occ).data,
        })


class ToggleSeatAPIView(APIView):
    """Allow assigned driver or admin to toggle an individual seat status."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, bus_id):
        bus = get_object_or_404(Bus, pk=bus_id)
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        seat_code = (request.data.get('seat_code') or '').strip().upper()
        new_status = (request.data.get('status') or '').strip().upper()
        try:
            seat, occ = toggle_individual_seat(bus, seat_code, new_status, user=request.user)
        except ValidationError as exc:
            return Response(
                {'ok': False, 'error': '; '.join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({
            'ok': True,
            'seat': {'seat_code': seat.seat_code, 'status': seat.status},
            'occupancy': SeatOccupancySerializer(occ).data,
        })
