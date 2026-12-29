"""Geospatial helpers, road distance/ETA calculation, road geometry, and real-time WebSocket broadcasting."""
import json
import math
import time
import urllib.request
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.utils import timezone

from buses.models import Bus
from routes.models import BusStop, Route, RouteStop
from .models import BusLocation

# Short-lived in-memory cache for OSRM point-to-point distance/duration lookups (avoid rate spikes)
_DISTANCE_CACHE: dict[tuple, tuple[float, dict]] = {}
_DISTANCE_CACHE_TTL_SEC = 15.0


def format_distance(distance_km: float | None) -> str:
    """Format distances < 1 km in metres (e.g. '850 metres'), otherwise '2.4 km'."""
    if distance_km is None:
        return '—'
    km = float(distance_km)
    if km < 1.0:
        metres = max(10, round((km * 1000.0) / 10) * 10)
        return f'{metres} metres'
    return f'{km:.1f} km'


def compute_distance_and_eta(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    speed_kmh: float | None = None,
    delay_minutes: int = 0,
    *,
    use_road_api: bool = True,
) -> dict:
    """
    Calculate straight-line Haversine distance AND attempt OSRM road driving distance/duration.
    Always labels explicitly whether distance & ETA are road-based or straight-line estimates,
    and notes that live traffic data is unavailable.
    """
    straight_km = haversine_km(lat1, lon1, lat2, lon2)
    distance_km = round(straight_km, 2)
    distance_source = 'straight_line'
    road_duration_min = None

    if use_road_api and straight_km >= 0.05 and straight_km <= 200.0:
        cache_key = (round(float(lat1), 4), round(float(lon1), 4), round(float(lat2), 4), round(float(lon2), 4))
        now = time.monotonic()
        cached = _DISTANCE_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _DISTANCE_CACHE_TTL_SEC:
            distance_km = cached[1]['distance_km']
            distance_source = cached[1]['distance_source']
            road_duration_min = cached[1]['road_duration_min']
        else:
            url = (
                f'{settings.OSRM_BASE_URL}/route/v1/driving/'
                f'{float(lon1):.6f},{float(lat1):.6f};{float(lon2):.6f},{float(lat2):.6f}'
                '?overview=false'
            )
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'CampusTransitCollegeBus/1.0'})
                with urllib.request.urlopen(req, timeout=2.5) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                if data.get('code') == 'Ok' and data.get('routes'):
                    r0 = data['routes'][0]
                    distance_km = round(float(r0['distance']) / 1000.0, 2)
                    road_duration_min = max(1, round(float(r0['duration']) / 60.0))
                    distance_source = 'road'
                    _DISTANCE_CACHE[cache_key] = (
                        now,
                        {
                            'distance_km': distance_km,
                            'distance_source': distance_source,
                            'road_duration_min': road_duration_min,
                        },
                    )
            except Exception:
                pass

    if road_duration_min is not None:
        eta_minutes = max(1, road_duration_min + int(delay_minutes or 0))
    else:
        eta_minutes = estimate_eta_minutes(distance_km, speed_kmh, delay_minutes)

    if delay_minutes and delay_minutes > 0:
        eta_status_label = f'Delayed ({delay_minutes} min)'
    elif eta_minutes <= 5 or distance_km <= 1.0:
        eta_status_label = 'Approaching pickup point'
    else:
        eta_status_label = 'En route'

    basis = (
        'Estimated (road distance & route speed · no live traffic)'
        if distance_source == 'road'
        else 'Estimated (straight-line distance & speed · no live traffic)'
    )
    return {
        'distance_km': round(distance_km, 1) if distance_km >= 1.0 else round(distance_km, 2),
        'distance_m': int(round(distance_km * 1000)),
        'distance_display': format_distance(distance_km),
        'straight_line_km': round(straight_km, 2),
        'distance_source': distance_source,
        'distance_source_label': 'Road distance' if distance_source == 'road' else 'Est. straight-line',
        'eta_minutes': eta_minutes,
        'eta_status_label': eta_status_label,
        'eta_basis': basis,
    }


def fetch_route_road_geometry(route: Route) -> tuple[list[list[float]], str]:
    """
    Return Leaflet-ready [lat, lng] road geometry for a route using cached OSRM
    driving path coordinates (converting OSRM GeoJSON [lng, lat] -> [lat, lng]).
    Falls back cleanly to stop-to-stop straight lines if OSRM is unavailable.
    """
    ordered = list(route.ordered_stops())
    if len(ordered) < 2:
        pts = [[float(rs.stop.latitude), float(rs.stop.longitude)] for rs in ordered]
        return pts, 'stops_only'

    # Return cached geometry when present
    if route.geometry_json:
        try:
            cached = json.loads(route.geometry_json)
            if isinstance(cached, list) and len(cached) >= 2:
                return cached, (route.geometry_source or 'road')
        except (TypeError, ValueError):
            pass

    stop_coords = [[float(rs.stop.latitude), float(rs.stop.longitude)] for rs in ordered]
    # OSRM expects lon,lat order separated by semicolons
    coord_param = ';'.join(f'{float(rs.stop.longitude):.6f},{float(rs.stop.latitude):.6f}' for rs in ordered)
    url = f'{settings.OSRM_BASE_URL}/route/v1/driving/{coord_param}?overview=full&geometries=geojson'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'CampusTransitCollegeBus/1.0'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('code') == 'Ok' and data.get('routes'):
            r0 = data['routes'][0]
            raw_coords = r0['geometry']['coordinates']
            # Convert GeoJSON [lng, lat] -> Leaflet [lat, lng]
            latlngs = [[round(float(lat), 6), round(float(lng), 6)] for lng, lat in raw_coords]
            if len(latlngs) >= 2:
                dist_km = round(float(r0.get('distance', 0)) / 1000.0, 2)
                dur_min = max(1, round(float(r0.get('duration', 0)) / 60.0))
                route.geometry_json = json.dumps(latlngs)
                route.geometry_source = 'road'
                route.estimated_distance_km = dist_km
                route.estimated_duration_min = dur_min
                route.save(update_fields=[
                    'geometry_json',
                    'geometry_source',
                    'estimated_distance_km',
                    'estimated_duration_min',
                    'updated_at',
                ])
                return latlngs, 'road'
    except Exception:
        pass

    return stop_coords, 'stops_fallback'


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two lat/lng points in kilometres."""
    r = 6371.0
    p1 = math.radians(float(lat1))
    p2 = math.radians(float(lat2))
    dp = math.radians(float(lat2) - float(lat1))
    dl = math.radians(float(lon2) - float(lon1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_latest_location(bus: Bus) -> BusLocation | None:
    return (
        BusLocation.objects.filter(bus=bus)
        .order_by('-recorded_at')
        .first()
    )


def estimate_eta_minutes(distance_km: float, speed_kmh: float | None = None, delay_minutes: int = 0) -> int:
    """Estimate arrival time in minutes using current speed (with sensible fallback)."""
    effective_speed = float(speed_kmh or 0)
    if effective_speed < 8:
        effective_speed = float(settings.DEFAULT_BUS_SPEED_KMH)
    base_minutes = (float(distance_km) / effective_speed) * 60.0
    return max(1, round(base_minutes) + int(delay_minutes or 0))


def find_next_stop(bus: Bus, location: BusLocation | None) -> BusStop | None:
    if not bus.assigned_route:
        return None
    route_stops = list(
        RouteStop.objects.filter(route=bus.assigned_route)
        .select_related('stop')
        .order_by('sequence_order')
    )
    if not route_stops:
        return None
    if location is None:
        return route_stops[0].stop
    nearest_idx = min(
        range(len(route_stops)),
        key=lambda i: haversine_km(
            location.latitude,
            location.longitude,
            route_stops[i].stop.latitude,
            route_stops[i].stop.longitude,
        ),
    )
    next_idx = min(nearest_idx + 1, len(route_stops) - 1)
    return route_stops[next_idx].stop


def serialize_location_payload(bus: Bus, location: BusLocation, pickup_stop: BusStop | None = None) -> dict:
    dist_info = {
        'distance_km': None,
        'distance_m': None,
        'distance_display': '—',
        'straight_line_km': None,
        'distance_source': None,
        'distance_source_label': None,
        'eta_minutes': None,
        'eta_status_label': 'No pickup selected',
        'eta_basis': None,
    }
    if pickup_stop is not None:
        dist_info = compute_distance_and_eta(
            location.latitude,
            location.longitude,
            pickup_stop.latitude,
            pickup_stop.longitude,
            float(location.speed_kmh),
            bus.delay_minutes,
        )
    next_stop = find_next_stop(bus, location)
    trip = getattr(location, 'trip', None)
    return {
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
        'trip_id': trip.id if trip else None,
        'trip_status': trip.status if trip else 'OFFLINE',
        'latitude': float(location.latitude),
        'longitude': float(location.longitude),
        'speed_kmh': float(location.speed_kmh),
        'heading': float(location.heading) if location.heading is not None else None,
        'accuracy_m': float(location.accuracy_m) if location.accuracy_m is not None else None,
        'source': location.source,
        'is_simulated': location.is_simulated,
        'recorded_at': location.recorded_at.isoformat(),
        'age_seconds': location.age_seconds,
        'freshness': location.freshness,
        'distance_km': dist_info['distance_km'],
        'distance_m': dist_info['distance_m'],
        'distance_display': dist_info['distance_display'],
        'straight_line_km': dist_info['straight_line_km'],
        'distance_source': dist_info['distance_source'],
        'distance_source_label': dist_info['distance_source_label'],
        'eta_minutes': dist_info['eta_minutes'],
        'eta_status_label': dist_info['eta_status_label'],
        'eta_basis': dist_info['eta_basis'],
        'next_stop': next_stop.label if next_stop else None,
        'status': bus.status,
        'display_status': bus.display_status,
        'status_variant': bus.status_variant,
        'available_seats': bus.available_seats,
        'total_seats': bus.total_capacity,
    }


def record_bus_location(
    bus: Bus,
    *,
    latitude: float,
    longitude: float,
    speed_kmh: float = 0,
    heading: float | None = None,
    accuracy_m: float | None = None,
    trip=None,
    source: str = BusLocation.Source.GPS,
    is_simulated: bool = False,
) -> BusLocation:
    """Persist a GPS/simulation coordinate ping and broadcast via Django Channels."""
    location = BusLocation.objects.create(
        bus=bus,
        trip=trip,
        latitude=round(float(latitude), 6),
        longitude=round(float(longitude), 6),
        speed_kmh=round(max(0.0, float(speed_kmh or 0)), 1),
        heading=round(float(heading), 1) if heading is not None else None,
        accuracy_m=round(float(accuracy_m), 1) if accuracy_m is not None else None,
        source=source,
        is_simulated=bool(is_simulated),
        recorded_at=timezone.now(),
    )

    # Mark bus active if currently offline (do not override MAINTENANCE or FULL)
    if bus.status == Bus.Status.OFFLINE:
        bus.status = Bus.Status.ON_TIME
        bus.save(update_fields=['status', 'updated_at'])

    channel_layer = get_channel_layer()
    if channel_layer is not None:
        message = {
            'type': 'location_update',
            'data': serialize_location_payload(bus, location),
        }
        async_to_sync(channel_layer.group_send)('transit_live', message)
        async_to_sync(channel_layer.group_send)(f'bus_{bus.id}', message)
        if bus.assigned_route_id:
            async_to_sync(channel_layer.group_send)(
                f'route_{bus.assigned_route_id}',
                message,
            )

    return location


def build_bus_comparison(
    pickup_stop: BusStop | None = None,
    destination_stop: BusStop | None = None,
    route_id: int | None = None,
    sort_by: str = 'eta',
    pickup_lat: float | None = None,
    pickup_lng: float | None = None,
    strict_exact_stop: bool = False,
    require_operational: bool = False,
    require_open_trip: bool = False,
    require_available_seats: bool = False,
    journey_date=None,
) -> list[dict]:
    """
    Match buses serving the requested pickup -> destination segment or route.
    When `strict_exact_stop=True` (enforced for students), ONLY routes containing the
    exact configured `pickup_stop` match — proximity alone never grants eligibility.
    """
    radius_km = float(getattr(settings, 'PICKUP_MATCH_RADIUS_KM', 2.5))
    matched_via_by_route: dict[int, tuple[str, float]] = {}

    if route_id:
        matching_routes = list(Route.objects.filter(pk=route_id, is_active=True))
        for r in matching_routes:
            matched_via_by_route[r.id] = ('route', 0.0)
    elif pickup_stop and destination_stop:
        pickup_map = {
            rs.route_id: rs.sequence_order
            for rs in RouteStop.objects.filter(stop=pickup_stop)
        }
        dest_map = {
            rs.route_id: rs.sequence_order
            for rs in RouteStop.objects.filter(stop=destination_stop)
        }
        valid_route_ids = [
            rid for rid, p_seq in pickup_map.items()
            if rid in dest_map and p_seq < dest_map[rid]
        ]
        for rid in valid_route_ids:
            matched_via_by_route[rid] = ('exact_stop', 0.0)

        # Proximity fallback is disabled whenever strict_exact_stop=True
        if pickup_stop and not strict_exact_stop:
            dest_rids = set(dest_map.keys())
            for r in Route.objects.filter(is_active=True).exclude(pk__in=valid_route_ids).prefetch_related('route_stops__stop'):
                if r.id not in dest_rids:
                    continue
                d_seq = dest_map[r.id]
                nearest_dist = None
                for rs in r.route_stops.all():
                    if rs.sequence_order < d_seq:
                        d = haversine_km(pickup_stop.latitude, pickup_stop.longitude, rs.stop.latitude, rs.stop.longitude)
                        if d <= radius_km and (nearest_dist is None or d < nearest_dist):
                            nearest_dist = d
                if nearest_dist is not None:
                    matched_via_by_route[r.id] = ('nearby_stop', round(nearest_dist, 2))
        matching_routes = list(Route.objects.filter(pk__in=matched_via_by_route.keys(), is_active=True))
    elif pickup_stop or (pickup_lat is not None and pickup_lng is not None):
        ref_lat = float(pickup_stop.latitude) if pickup_stop else float(pickup_lat)
        ref_lng = float(pickup_stop.longitude) if pickup_stop else float(pickup_lng)
        if pickup_stop:
            for rid in RouteStop.objects.filter(stop=pickup_stop).values_list('route_id', flat=True):
                matched_via_by_route[rid] = ('exact_stop', 0.0)
        if not strict_exact_stop:
            for r in Route.objects.filter(is_active=True).exclude(pk__in=matched_via_by_route.keys()).prefetch_related('route_stops__stop'):
                nearest_dist = None
                for rs in r.route_stops.all():
                    d = haversine_km(ref_lat, ref_lng, rs.stop.latitude, rs.stop.longitude)
                    if d <= radius_km and (nearest_dist is None or d < nearest_dist):
                        nearest_dist = d
                if nearest_dist is not None:
                    matched_via_by_route[r.id] = ('nearby_stop', round(nearest_dist, 2))
        matching_routes = list(Route.objects.filter(pk__in=matched_via_by_route.keys(), is_active=True))
    else:
        if strict_exact_stop:
            return []
        matching_routes = list(Route.objects.filter(is_active=True))
        for r in matching_routes:
            matched_via_by_route[r.id] = ('all', 0.0)

    route_ids = [r.id for r in matching_routes]
    bus_qs = Bus.objects.filter(is_active=True, assigned_route_id__in=route_ids)
    if require_operational:
        bus_qs = bus_qs.exclude(status__in=[Bus.Status.MAINTENANCE, Bus.Status.OFFLINE])
    buses = list(
        bus_qs.select_related('assigned_route', 'assigned_driver__user', 'seat_occupancy')
    )

    if require_open_trip:
        from trips.models import Trip
        open_trip_qs = Trip.objects.filter(
            bus__in=buses,
            status__in=[Trip.Status.SCHEDULED, Trip.Status.BOARDING, Trip.Status.ACTIVE, Trip.Status.DELAYED],
        )
        if journey_date:
            open_trip_qs = open_trip_qs.filter(journey_date=journey_date)
        else:
            open_trip_qs = open_trip_qs.filter(journey_date__gte=timezone.localdate())
        open_bus_ids = set(open_trip_qs.values_list('bus_id', flat=True))
        buses = [b for b in buses if b.id in open_bus_ids]

    if require_available_seats:
        buses = [b for b in buses if b.available_seats > 0]

    items = []
    for bus in buses:
        loc = get_latest_location(bus)
        ref_stop = pickup_stop
        if ref_stop is None and bus.assigned_route:
            first_rs = bus.assigned_route.ordered_stops().first()
            ref_stop = first_rs.stop if first_rs else None

        if loc is not None and ref_stop is not None:
            dist_info = compute_distance_and_eta(
                loc.latitude,
                loc.longitude,
                ref_stop.latitude,
                ref_stop.longitude,
                float(loc.speed_kmh),
                bus.delay_minutes,
            )
            distance_km = dist_info['distance_km']
            distance_display = dist_info['distance_display']
            distance_source = dist_info['distance_source']
            distance_source_label = dist_info['distance_source_label']
            straight_line_km = dist_info['straight_line_km']
            eta_minutes = dist_info['eta_minutes']
            eta_status_label = dist_info['eta_status_label']
            eta_basis = dist_info['eta_basis']
            freshness = loc.freshness
            is_simulated = loc.is_simulated
            last_updated = loc.recorded_at
            next_stop = find_next_stop(bus, loc)
            lat = float(loc.latitude)
            lng = float(loc.longitude)
        else:
            distance_km = None
            distance_display = '—'
            distance_source = None
            distance_source_label = None
            straight_line_km = None
            eta_minutes = None
            eta_status_label = 'No GPS signal'
            eta_basis = 'Awaiting live GPS from driver'
            freshness = 'offline'
            is_simulated = False
            last_updated = None
            next_stop = ref_stop
            lat = None
            lng = None

        available = bus.available_seats
        # Balanced score: favor buses with seats open, faster ETA, and not delayed/offline.
        if available <= 0 or bus.status in (Bus.Status.MAINTENANCE, Bus.Status.OFFLINE):
            score = -9999.0
        else:
            eta_val = eta_minutes if eta_minutes is not None else 60
            seat_bonus = min(available, 20) * 1.15
            delay_penalty = bus.delay_minutes * 1.5
            score = (35.0 - eta_val * 2.2) + seat_bonus - delay_penalty
            if bus.status == Bus.Status.ON_TIME and available >= 10:
                score += 4.0

        match_type, match_dist = matched_via_by_route.get(bus.assigned_route_id, ('all', 0.0))
        items.append({
            'bus': bus,
            'bus_id': bus.id,
            'bus_number': bus.bus_number,
            'bus_code': bus.bus_code,
            'display_label': bus.display_label,
            'name': bus.display_label,
            'assigned_area': bus.assigned_area,
            'registration_number': bus.registration_number,
            'route_id': bus.assigned_route_id,
            'route_title': bus.assigned_route.display_title if bus.assigned_route else 'Unassigned',
            'route_code': bus.assigned_route.route_code if bus.assigned_route else '—',
            'matched_via': match_type,
            'match_distance_km': match_dist,
            'driver_name': bus.assigned_driver.user.display_name if bus.assigned_driver else 'Unassigned',
            'total_seats': bus.total_capacity,
            'occupied_seats': bus.occupied_seats,
            'reserved_seats': bus.reserved_seats,
            'available_seats': available,
            'occupancy_percent': bus.occupancy_percent,
            'status': bus.status,
            'display_status': bus.display_status,
            'status_variant': bus.status_variant,
            'delay_minutes': bus.delay_minutes,
            'distance_km': distance_km,
            'distance_display': distance_display,
            'distance_source': distance_source,
            'distance_source_label': distance_source_label,
            'straight_line_km': straight_line_km,
            'eta_minutes': eta_minutes,
            'eta_status_label': eta_status_label,
            'eta_basis': eta_basis,
            'freshness': freshness,
            'is_simulated': is_simulated,
            'last_updated': last_updated,
            'last_updated_iso': last_updated.isoformat() if last_updated else None,
            'next_stop': next_stop.label if next_stop else '—',
            'latitude': lat,
            'longitude': lng,
            'score': round(score, 2),
            'is_recommended': False,
        })

    # Highlight best match (never hides any other bus)
    eligible = [item for item in items if item['available_seats'] > 0 and item['score'] > -9000]
    if eligible:
        best = max(eligible, key=lambda x: x['score'])
        best['is_recommended'] = True

    if sort_by == 'seats':
        items.sort(key=lambda x: (-x['available_seats'], x['eta_minutes'] if x['eta_minutes'] is not None else 999))
    elif sort_by == 'distance':
        items.sort(key=lambda x: (x['distance_km'] if x['distance_km'] is not None else 999, -x['available_seats']))
    elif sort_by == 'convenience':
        items.sort(key=lambda x: (-x['score'], x['eta_minutes'] if x['eta_minutes'] is not None else 999))
    else:
        items.sort(key=lambda x: (x['eta_minutes'] if x['eta_minutes'] is not None else 999, -x['available_seats']))

    return items
