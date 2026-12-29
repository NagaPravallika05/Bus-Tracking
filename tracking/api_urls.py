from django.urls import path
from . import api_views

urlpatterns = [
    path('live/', api_views.LiveTrackingAPIView.as_view(), name='api_live_tracking'),
    path('update/', api_views.UpdateLocationAPIView.as_view(), name='api_update_location'),
    path('history/<int:trip_id>/', api_views.TripGPSHistoryAPIView.as_view(), name='api_trip_gps_history'),
    path('route-geometry/<int:route_id>/', api_views.RouteGeometryAPIView.as_view(), name='api_route_geometry'),
]
