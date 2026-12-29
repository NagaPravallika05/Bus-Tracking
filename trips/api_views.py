from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsAdminOrReadOnly, IsAssignedDriverOrAdmin
from buses.models import Bus
from .models import Trip
from .serializers import TripSerializer


def _broadcast_trip(trip: Trip):
    layer = get_channel_layer()
    if layer is None:
        return
    async_to_sync(layer.group_send)(
        'transit_live',
        {
            'type': 'trip_update',
            'data': {
                'trip_id': trip.id,
                'bus_id': trip.bus_id,
                'bus_code': trip.bus.bus_code,
                'status': trip.status,
                'bus_status': trip.bus.display_status,
                'is_simulation': trip.is_simulation,
            },
        },
    )


class TripViewSet(viewsets.ModelViewSet):
    queryset = Trip.objects.select_related('bus', 'route', 'driver__user')
    serializer_class = TripSerializer
    permission_classes = [IsAdminOrReadOnly]

    @action(detail=False, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def start(self, request):
        bus_id = request.data.get('bus_id')
        is_simulation = bool(request.data.get('is_simulation', False))
        bus = get_object_or_404(Bus, pk=bus_id)
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not bus.assigned_route:
            return Response(
                {'ok': False, 'error': 'No route is assigned to this bus.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        trip = Trip.objects.filter(
            bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.PAUSED, Trip.Status.DELAYED]
        ).first()
        now = timezone.now()
        if trip is None:
            trip = Trip.objects.create(
                bus=bus,
                route=bus.assigned_route,
                driver=bus.assigned_driver,
                shift=Trip.Shift.MORNING if now.hour < 12 else (
                    Trip.Shift.AFTERNOON if now.hour < 17 else Trip.Shift.EVENING
                ),
                scheduled_start=now.time(),
                scheduled_end=now.time(),
                actual_start=now,
                status=Trip.Status.ACTIVE,
                is_simulation=is_simulation,
            )
        else:
            trip.status = Trip.Status.ACTIVE
            trip.is_simulation = is_simulation
            trip.actual_start = trip.actual_start or now
            trip.save(update_fields=['status', 'is_simulation', 'actual_start'])

        bus.status = Bus.Status.FULL if bus.available_seats == 0 else Bus.Status.ON_TIME
        bus.save(update_fields=['status', 'updated_at'])
        _broadcast_trip(trip)
        return Response({'ok': True, 'trip': TripSerializer(trip).data})

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def pause(self, request, pk=None):
        trip = self.get_object()
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, trip.bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        if trip.status not in (Trip.Status.ACTIVE, Trip.Status.DELAYED):
            return Response(
                {'ok': False, 'error': 'Only an active trip can be paused.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        trip.status = Trip.Status.PAUSED
        trip.save(update_fields=['status'])
        _broadcast_trip(trip)
        return Response({'ok': True, 'trip': TripSerializer(trip).data})

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def resume(self, request, pk=None):
        trip = self.get_object()
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, trip.bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        if trip.status != Trip.Status.PAUSED:
            return Response(
                {'ok': False, 'error': 'Only a paused trip can be resumed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        trip.status = Trip.Status.ACTIVE
        trip.save(update_fields=['status'])
        _broadcast_trip(trip)
        return Response({'ok': True, 'trip': TripSerializer(trip).data})

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def end(self, request, pk=None):
        trip = self.get_object()
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, trip.bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        trip.status = Trip.Status.COMPLETED
        trip.actual_end = timezone.now()
        trip.save(update_fields=['status', 'actual_end'])
        trip.bus.status = Bus.Status.OFFLINE
        trip.bus.save(update_fields=['status', 'updated_at'])
        _broadcast_trip(trip)
        return Response({'ok': True, 'trip': TripSerializer(trip).data})
