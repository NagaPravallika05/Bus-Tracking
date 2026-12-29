from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAssignedDriverOrAdmin
from buses.models import Bus
from routes.models import BusStop, Route, RouteStop
from trips.models import Trip
from .models import BusLocation
from .services import (
    fetch_route_road_geometry,
    get_latest_location,
    record_bus_location,
    serialize_location_payload,
)


class LiveTrackingAPIView(APIView):
    """Returns latest coordinates, road geometry, shared stops, distance, and ETA."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        route_id = request.query_params.get('route')
        pickup_id = request.query_params.get('pickup')
        include_geometry = request.query_params.get('geometry', '1') != '0'
        pickup_stop = BusStop.objects.filter(pk=pickup_id).first() if pickup_id else None

        buses = Bus.objects.filter(is_active=True).select_related(
            'assigned_route', 'assigned_driver__user', 'seat_occupancy'
        )
        route_qs = Route.objects.filter(is_active=True).prefetch_related('route_stops__stop')
        if route_id and route_id.isdigit():
            buses = buses.filter(assigned_route_id=int(route_id))
            route_qs = route_qs.filter(pk=int(route_id))

        # Build shared-route lookup per stop_id so stop popups reveal every route serving a village/stop
        stop_routes: dict[int, list[str]] = {}
        for rs in RouteStop.objects.select_related('route').filter(route__is_active=True):
            stop_routes.setdefault(rs.stop_id, []).append(rs.route.route_code)

        positions = []
        for bus in buses:
            active_trip = Trip.objects.filter(
                bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.PAUSED, Trip.Status.DELAYED]
            ).first()
            loc = get_latest_location(bus)
            if loc:
                item = serialize_location_payload(bus, loc, pickup_stop)
                if active_trip:
                    item['trip_id'] = active_trip.id
                    item['trip_status'] = active_trip.status
                positions.append(item)
            else:
                positions.append({
                    'bus_id': bus.id,
                    'bus_number': bus.bus_number,
                    'bus_code': bus.bus_code,
                    'display_label': bus.display_label,
                    'bus_name': bus.display_label,
                    'assigned_area': bus.assigned_area,
                    'driver_name': bus.assigned_driver.user.display_name if bus.assigned_driver else 'Unassigned',
                    'registration_number': bus.registration_number,
                    'route_id': bus.assigned_route_id,
                    'route_code': bus.assigned_route.route_code if bus.assigned_route else None,
                    'trip_id': active_trip.id if active_trip else None,
                    'trip_status': active_trip.status if active_trip else 'OFFLINE',
                    'latitude': None,
                    'longitude': None,
                    'speed_kmh': 0,
                    'source': None,
                    'is_simulated': False,
                    'recorded_at': None,
                    'age_seconds': None,
                    'freshness': 'offline',
                    'distance_km': None,
                    'eta_minutes': None,
                    'next_stop': None,
                    'status': bus.status,
                    'display_status': bus.display_status,
                    'status_variant': bus.status_variant,
                    'available_seats': bus.available_seats,
                    'total_seats': bus.total_capacity,
                })

        routes_data = []
        for route in route_qs:
            stops = [
                {
                    'id': rs.stop.id,
                    'code': rs.stop.code,
                    'name': rs.stop.name,
                    'label': rs.stop.label,
                    'sequence': rs.sequence_order,
                    'offset_min': rs.scheduled_offset_minutes,
                    'lat': float(rs.stop.latitude),
                    'lng': float(rs.stop.longitude),
                    'shared_routes': stop_routes.get(rs.stop.id, [route.route_code]),
                }
                for rs in route.ordered_stops()
            ]
            geometry, geometry_source = ([], 'omitted')
            if include_geometry and len(stops) >= 2:
                geometry, geometry_source = fetch_route_road_geometry(route)
            routes_data.append({
                'id': route.id,
                'route_code': route.route_code,
                'title': route.display_title,
                'start_location': route.start_location,
                'destination': route.destination,
                'color_hex': route.color_hex,
                'stops': stops,
                'geometry': geometry,
                'geometry_source': geometry_source,
            })

        from routes.models import TransitConfig
        cfg = TransitConfig.objects.filter(pk=1).first()
        college_payload = {
            'name': cfg.college_name if cfg else settings.COLLEGE_NAME,
            'lat': float(cfg.college_latitude) if cfg else settings.COLLEGE_LATITUDE,
            'lng': float(cfg.college_longitude) if cfg else settings.COLLEGE_LONGITUDE,
        }
        return Response({
            'ok': True,
            'college': college_payload,
            'buses': positions,
            'routes': routes_data,
        })


class RouteGeometryAPIView(APIView):
    """Fetch (and cache) actual road-snapped Leaflet [lat, lng] geometry for a route."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, route_id):
        route = get_object_or_404(Route, pk=route_id)
        if request.query_params.get('refresh') == '1':
            route.invalidate_geometry_cache()
        geometry, source = fetch_route_road_geometry(route)
        return Response({
            'ok': True,
            'route_id': route.id,
            'route_code': route.route_code,
            'geometry_source': source,
            'geometry': geometry,
        })


class UpdateLocationAPIView(APIView):
    """Receive GPS (or clearly labelled simulation) coordinates from assigned driver/admin."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        bus_id = request.data.get('bus_id')
        bus = get_object_or_404(Bus, pk=bus_id)
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            lat = float(request.data['latitude'])
            lng = float(request.data['longitude'])
        except (KeyError, TypeError, ValueError):
            return Response(
                {'ok': False, 'error': 'Valid latitude and longitude are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return Response(
                {'ok': False, 'error': 'Coordinates are out of valid latitude/longitude bounds.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        is_simulated = bool(request.data.get('is_simulated', False))
        source = BusLocation.Source.SIMULATION if is_simulated else (
            BusLocation.Source.ADMIN if request.user.is_admin_role else BusLocation.Source.GPS
        )
        active_trip = Trip.objects.filter(
            bus=bus, status__in=[Trip.Status.ACTIVE, Trip.Status.PAUSED, Trip.Status.DELAYED]
        ).first()
        if active_trip and active_trip.status == Trip.Status.PAUSED:
            return Response(
                {'ok': False, 'error': 'Trip is currently paused. Resume the trip before sending GPS updates.'},
                status=status.HTTP_409_CONFLICT,
            )
        if active_trip and active_trip.is_simulation != is_simulated:
            return Response(
                {'ok': False, 'error': 'Cannot mix Real GPS and Simulation Mode updates on the same trip.'},
                status=status.HTTP_409_CONFLICT,
            )

        loc = record_bus_location(
            bus,
            latitude=lat,
            longitude=lng,
            speed_kmh=request.data.get('speed_kmh', 0),
            heading=request.data.get('heading'),
            accuracy_m=request.data.get('accuracy_m'),
            trip=active_trip,
            source=source,
            is_simulated=is_simulated,
        )
        return Response({
            'ok': True,
            'location': serialize_location_payload(bus, loc),
        })


class TripGPSHistoryAPIView(APIView):
    """Retrieve complete saved GPS breadcrumb trail for a trip (assigned driver or Head of Bus Dept)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, trip_id):
        trip = get_object_or_404(Trip.objects.select_related('bus'), pk=trip_id)
        perm = IsAssignedDriverOrAdmin()
        if not perm.has_object_permission(request, self, trip.bus):
            return Response(
                {'ok': False, 'error': perm.message},
                status=status.HTTP_403_FORBIDDEN,
            )
        points = BusLocation.objects.filter(trip=trip).order_by('recorded_at')
        return Response({
            'ok': True,
            'trip_id': trip.id,
            'bus_label': trip.bus.display_label,
            'is_simulation': trip.is_simulation,
            'count': points.count(),
            'points': [
                {
                    'lat': float(p.latitude),
                    'lng': float(p.longitude),
                    'speed_kmh': float(p.speed_kmh),
                    'heading': float(p.heading) if p.heading is not None else None,
                    'accuracy_m': float(p.accuracy_m) if p.accuracy_m is not None else None,
                    'is_simulated': p.is_simulated,
                    'source': p.source,
                    'recorded_at': p.recorded_at.isoformat(),
                }
                for p in points
            ],
        })
