from django.urls import path
from rest_framework.routers import DefaultRouter
from .api_views import BusStopViewSet, GeocodePlaceAPIView, RouteViewSet

router = DefaultRouter()
router.register('stops', BusStopViewSet, basename='busstop')
router.register('', RouteViewSet, basename='route')

urlpatterns = [
    path('geocode/', GeocodePlaceAPIView.as_view(), name='api_geocode_place'),
] + router.urls
