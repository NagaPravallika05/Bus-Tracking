"""Global template context values for CampusTransit UI badges and config."""
from django.conf import settings


def transit_context(request):
    gps_live_count = 0
    if request.user.is_authenticated:
        try:
            from buses.models import Bus
            from tracking.services import get_latest_location

            for bus in Bus.objects.filter(is_active=True)[:30]:
                loc = get_latest_location(bus)
                if loc and loc.freshness == 'live':
                    gps_live_count += 1
        except Exception:
            gps_live_count = 0
    college_name = settings.COLLEGE_NAME
    college_lat = settings.COLLEGE_LATITUDE
    college_lng = settings.COLLEGE_LONGITUDE
    pickup_radius = settings.PICKUP_MATCH_RADIUS_KM
    try:
        from routes.models import TransitConfig
        cfg = TransitConfig.objects.filter(pk=1).first()
        if cfg:
            college_name = cfg.college_name
            college_lat = float(cfg.college_latitude)
            college_lng = float(cfg.college_longitude)
            pickup_radius = float(cfg.pickup_match_radius_km)
    except Exception:
        pass
    from accounts.demo import is_client_demo_enabled, is_demo_head, is_demo_user
    return {
        'osm_tile_url': settings.MAP_TILE_URL,
        'map_tile_url': settings.MAP_TILE_URL,
        'map_tile_attribution': settings.MAP_TILE_ATTRIBUTION,
        'map_tile_api_key': settings.MAP_TILE_API_KEY,
        'map_tile_subdomains': settings.MAP_TILE_SUBDOMAINS,
        'college_name': college_name,
        'college_lat': college_lat,
        'college_lng': college_lng,
        'pickup_match_radius_km': pickup_radius,
        'gps_stale_seconds': settings.GPS_STALE_SECONDS,
        'gps_offline_seconds': settings.GPS_OFFLINE_SECONDS,
        'gps_live_count': gps_live_count,
        'is_client_demo': is_demo_user(request.user),
        'is_demo_head': is_demo_head(request.user),
        'client_demo_enabled': is_client_demo_enabled(),
    }
