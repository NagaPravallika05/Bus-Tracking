from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsAdminOrReadOnly
from routes.models import BusStop
from seats.services import ensure_occupancy
from tracking.services import build_bus_comparison
from .models import Bus
from .serializers import BusSerializer, SeatSerializer


class BusViewSet(viewsets.ModelViewSet):
    queryset = Bus.objects.select_related(
        'assigned_route', 'assigned_driver__user', 'seat_occupancy'
    )
    serializer_class = BusSerializer
    permission_classes = [IsAdminOrReadOnly]

    def perform_create(self, serializer):
        bus = serializer.save()
        bus.generate_seats()
        ensure_occupancy(bus)

    @action(detail=True, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def seats(self, request, pk=None):
        bus = self.get_object()
        bus.generate_seats()
        occ = ensure_occupancy(bus)
        return Response({
            'ok': True,
            'bus': BusSerializer(bus).data,
            'occupancy': {
                'total_seats': occ.total_seats,
                'occupied_seats': occ.occupied_seats,
                'reserved_seats': occ.reserved_seats,
                'available_seats': occ.available_seats,
                'source': occ.source,
                'updated_at': occ.updated_at.isoformat(),
            },
            'seats': SeatSerializer(bus.seats.all(), many=True).data,
        })

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def compare(self, request):
        pickup_id = request.query_params.get('pickup')
        dest_id = request.query_params.get('destination')
        route_id = request.query_params.get('route')
        sort_by = request.query_params.get('sort', 'eta')
        journey_date_raw = (request.query_params.get('date') or '').strip()
        from datetime import date as _date
        jdate = None
        if journey_date_raw:
            try:
                jdate = _date.fromisoformat(journey_date_raw)
            except ValueError:
                jdate = None

        dest_stop = BusStop.objects.filter(pk=dest_id).first() if dest_id else None
        if request.user.is_student:
            sp = getattr(request.user, 'student_profile', None)
            if not sp or not sp.can_reserve_seats or not sp.default_pickup_stop:
                return Response({
                    'ok': True,
                    'sort': sort_by,
                    'count': 0,
                    'pickup': sp.default_pickup_stop.name if (sp and sp.default_pickup_stop) else None,
                    'destination': dest_stop.name if dest_stop else None,
                    'strict_pickup_enforced': True,
                    'error': 'Transport fee payment verification and an approved pickup location are required to view eligible buses.',
                    'buses': [],
                })
            # Strictly lock students to their officially approved pickup location — ignore tampered query params.
            pickup_stop = sp.default_pickup_stop
            dest_stop = sp.default_destination_stop or dest_stop
            results = build_bus_comparison(
                pickup_stop=pickup_stop,
                destination_stop=dest_stop,
                route_id=None,
                sort_by=sort_by,
                strict_exact_stop=True,
                require_operational=True,
                require_open_trip=True,
                require_available_seats=True,
                journey_date=jdate,
            )
        else:
            pickup_stop = BusStop.objects.filter(pk=pickup_id).first() if pickup_id else None
            rid = int(route_id) if route_id and route_id.isdigit() else None
            results = build_bus_comparison(
                pickup_stop=pickup_stop,
                destination_stop=dest_stop,
                route_id=rid,
                sort_by=sort_by,
            )
        # Drop ORM object before JSON serialization
        serialized = [
            {k: v for k, v in item.items() if k not in ('bus', 'last_updated')}
            for item in results
        ]
        return Response({
            'ok': True,
            'sort': sort_by,
            'count': len(serialized),
            'pickup': pickup_stop.name if pickup_stop else None,
            'destination': dest_stop.name if dest_stop else None,
            'strict_pickup_enforced': request.user.is_student,
            'buses': serialized,
        })
