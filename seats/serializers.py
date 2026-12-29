from rest_framework import serializers
from .models import BookingHistory, SeatOccupancy, SeatReservation


class SeatOccupancySerializer(serializers.ModelSerializer):
    bus_code = serializers.CharField(source='bus.bus_code', read_only=True)
    available_seats = serializers.ReadOnlyField()

    class Meta:
        model = SeatOccupancy
        fields = [
            'id',
            'bus',
            'bus_code',
            'total_seats',
            'occupied_seats',
            'reserved_seats',
            'available_seats',
            'source',
            'updated_at',
        ]


class BookingHistorySerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source='get_action_display', read_only=True)

    class Meta:
        model = BookingHistory
        fields = ['id', 'action', 'action_label', 'note', 'created_at']


class SeatReservationSerializer(serializers.ModelSerializer):
    seat_code = serializers.CharField(source='seat.seat_code', read_only=True)
    bus_code = serializers.CharField(source='bus.bus_code', read_only=True)
    route_title = serializers.CharField(source='route.display_title', read_only=True, default='')
    pickup_stop_name = serializers.CharField(source='pickup_stop.name', read_only=True, default='')
    destination_stop_name = serializers.CharField(source='destination_stop.name', read_only=True, default='')
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    is_cancellable = serializers.ReadOnlyField()
    history = BookingHistorySerializer(many=True, read_only=True)

    class Meta:
        model = SeatReservation
        fields = [
            'id',
            'booking_code',
            'bus',
            'bus_code',
            'route',
            'route_title',
            'seat',
            'seat_code',
            'pickup_stop',
            'pickup_stop_name',
            'destination_stop',
            'destination_stop_name',
            'journey_date',
            'status',
            'status_label',
            'is_cancellable',
            'cancelled_at',
            'created_at',
            'history',
        ]
