from django.contrib import admin
from .models import BusLocation


@admin.register(BusLocation)
class BusLocationAdmin(admin.ModelAdmin):
    list_display = ('bus', 'latitude', 'longitude', 'speed_kmh', 'source', 'is_simulated', 'recorded_at')
    list_filter = ('source', 'is_simulated', 'bus')
