import json
import urllib.parse
import urllib.request
from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrReadOnly, IsAdminRole
from .models import BusStop, Route
from .serializers import BusStopSerializer, RouteSerializer


class BusStopViewSet(viewsets.ModelViewSet):
    queryset = BusStop.objects.all()
    serializer_class = BusStopSerializer
    permission_classes = [IsAdminOrReadOnly]


class RouteViewSet(viewsets.ModelViewSet):
    queryset = Route.objects.prefetch_related('route_stops__stop', 'buses')
    serializer_class = RouteSerializer
    permission_classes = [IsAdminOrReadOnly]


class GeocodePlaceAPIView(APIView):
    """
    Proxy OpenStreetMap Nominatim geocoding scoped to India / Tadepalligudem region
    so the Head of Bus Department can look up and verify real local village & stop coordinates.
    """

    permission_classes = [IsAdminRole]

    def get(self, request):
        query = (request.query_params.get('q') or '').strip()
        if len(query) < 2:
            return Response(
                {'ok': False, 'error': 'Enter at least 2 characters to search.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Bias search around Tadepalligudem, West Godavari, Andhra Pradesh, India
        params = urllib.parse.urlencode({
            'q': f'{query}, Andhra Pradesh, India' if 'india' not in query.lower() else query,
            'format': 'jsonv2',
            'countrycodes': 'in',
            'limit': 6,
            'addressdetails': 1,
            'viewbox': '81.15,17.10,81.95,16.50',
            'bounded': 0,
        })
        url = f'https://nominatim.openstreetmap.org/search?{params}'
        try:
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'CampusTransitTadepalligudem/1.0 (college-bus-management)'},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                raw = json.loads(resp.read().decode('utf-8'))
            results = [
                {
                    'display_name': item.get('display_name', ''),
                    'name': item.get('name') or item.get('display_name', '').split(',')[0],
                    'lat': round(float(item['lat']), 6),
                    'lng': round(float(item['lon']), 6),
                    'type': item.get('type', ''),
                }
                for item in raw
                if 'lat' in item and 'lon' in item
            ]
            return Response({'ok': True, 'results': results})
        except Exception as exc:
            return Response(
                {'ok': False, 'error': f'Geocoding lookup failed: {exc}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
