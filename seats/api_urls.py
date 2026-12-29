from django.urls import path
from . import api_views

urlpatterns = [
    path('bus/<int:bus_id>/', api_views.BusOccupancyAPIView.as_view(), name='api_bus_occupancy'),
    path('bus/<int:bus_id>/reserve/', api_views.ReserveSeatAPIView.as_view(), name='api_reserve_seat'),
    path('bus/<int:bus_id>/toggle/', api_views.ToggleSeatAPIView.as_view(), name='api_toggle_seat'),
    path('reservations/', api_views.MyReservationsAPIView.as_view(), name='api_my_reservations'),
    path('reservations/<str:booking_code>/cancel/', api_views.CancelReservationAPIView.as_view(), name='api_cancel_reservation'),
]
