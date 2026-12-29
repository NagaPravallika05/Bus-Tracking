from rest_framework import serializers
from .models import BusStop, Route, RouteStop


class BusStopSerializer(serializers.ModelSerializer):
    label = serializers.ReadOnlyField()

    class Meta:
        model = BusStop
        fields = ['id', 'code', 'name', 'short_name', 'label', 'landmark', 'latitude', 'longitude', 'is_verified', 'is_active']


class RouteStopSerializer(serializers.ModelSerializer):
    stop = BusStopSerializer(read_only=True)
    stop_id = serializers.PrimaryKeyRelatedField(
        queryset=BusStop.objects.all(), source='stop', write_only=True
    )

    class Meta:
        model = RouteStop
        fields = ['id', 'sequence_order', 'stop', 'stop_id', 'scheduled_offset_minutes', 'distance_from_start_km']


class RouteSerializer(serializers.ModelSerializer):
    display_title = serializers.ReadOnlyField()
    stops = RouteStopSerializer(source='route_stops', many=True, read_only=True)
    bus_count = serializers.IntegerField(source='buses.count', read_only=True)

    class Meta:
        model = Route
        fields = [
            'id',
            'route_code',
            'name',
            'start_location',
            'destination',
            'display_title',
            'description',
            'color_hex',
            'estimated_distance_km',
            'estimated_duration_min',
            'is_active',
            'bus_count',
            'stops',
        ]
