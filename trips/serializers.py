from rest_framework import serializers
from .models import StudentJourney, Trip


class TripSerializer(serializers.ModelSerializer):
    bus_code = serializers.CharField(source='bus.bus_code', read_only=True)
    route_title = serializers.CharField(source='route.display_title', read_only=True)
    driver_name = serializers.SerializerMethodField()

    class Meta:
        model = Trip
        fields = [
            'id',
            'bus',
            'bus_code',
            'route',
            'route_title',
            'driver',
            'driver_name',
            'shift',
            'scheduled_start',
            'scheduled_end',
            'actual_start',
            'actual_end',
            'status',
            'delay_minutes',
            'is_simulation',
            'notes',
        ]

    def get_driver_name(self, obj):
        return obj.driver.user.display_name if obj.driver else None


class StudentJourneySerializer(serializers.ModelSerializer):
    bus_code = serializers.CharField(source='bus.bus_code', read_only=True)
    route_title = serializers.CharField(source='bus.assigned_route.display_title', read_only=True, default='')

    class Meta:
        model = StudentJourney
        fields = [
            'id',
            'bus',
            'bus_code',
            'route_title',
            'pickup_stop',
            'destination_stop',
            'seat_code',
            'status',
            'updated_at',
        ]
