from rest_framework import serializers
from .models import Bus, Seat


class SeatSerializer(serializers.ModelSerializer):
    class Meta:
        model = Seat
        fields = ['id', 'seat_code', 'row_number', 'col_label', 'seat_type', 'status']


class BusSerializer(serializers.ModelSerializer):
    display_label = serializers.ReadOnlyField()
    route_code = serializers.CharField(source='assigned_route.route_code', read_only=True, default=None)
    route_title = serializers.CharField(source='assigned_route.display_title', read_only=True, default=None)
    driver_name = serializers.SerializerMethodField()
    occupied_seats = serializers.ReadOnlyField()
    reserved_seats = serializers.ReadOnlyField()
    available_seats = serializers.ReadOnlyField()
    occupancy_percent = serializers.ReadOnlyField()
    display_status = serializers.ReadOnlyField()
    status_variant = serializers.ReadOnlyField()

    class Meta:
        model = Bus
        fields = [
            'id',
            'bus_number',
            'bus_code',
            'display_label',
            'registration_number',
            'name',
            'assigned_area',
            'total_capacity',
            'occupied_seats',
            'reserved_seats',
            'available_seats',
            'occupancy_percent',
            'assigned_driver',
            'driver_name',
            'assigned_route',
            'route_code',
            'route_title',
            'status',
            'display_status',
            'status_variant',
            'delay_minutes',
            'is_active',
        ]

    def get_driver_name(self, obj):
        if obj.assigned_driver and obj.assigned_driver.user:
            return obj.assigned_driver.user.display_name
        return None
