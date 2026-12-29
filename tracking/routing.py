from django.urls import path
from . import consumers

websocket_urlpatterns = [
    path('ws/tracking/', consumers.TransitLiveConsumer.as_asgi()),
    path('ws/tracking/bus/<int:bus_id>/', consumers.BusLiveConsumer.as_asgi()),
    path('ws/tracking/route/<int:route_id>/', consumers.RouteLiveConsumer.as_asgi()),
]
