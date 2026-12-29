from rest_framework import serializers
from .models import DriverProfile, StudentProfile, User


class UserSerializer(serializers.ModelSerializer):
    display_name = serializers.ReadOnlyField()
    initials = serializers.ReadOnlyField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'display_name',
            'initials',
            'role',
            'phone',
            'is_active',
        ]
        read_only_fields = ['id', 'role']


class StudentProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    pickup_stop_name = serializers.CharField(
        source='default_pickup_stop.name', read_only=True, default=None
    )
    destination_stop_name = serializers.CharField(
        source='default_destination_stop.name', read_only=True, default=None
    )

    class Meta:
        model = StudentProfile
        fields = [
            'id',
            'user',
            'student_id',
            'department',
            'year_of_study',
            'default_pickup_stop',
            'pickup_stop_name',
            'default_destination_stop',
            'destination_stop_name',
            'created_at',
        ]


class DriverProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    assigned_bus_code = serializers.SerializerMethodField()

    class Meta:
        model = DriverProfile
        fields = [
            'id',
            'user',
            'employee_id',
            'license_number',
            'experience_years',
            'is_available',
            'assigned_bus_code',
            'created_at',
        ]

    def get_assigned_bus_code(self, obj):
        bus = getattr(obj, 'assigned_bus', None)
        return bus.bus_code if bus else None
