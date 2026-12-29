from django.contrib import admin
from .models import Bus, Seat


@admin.register(Bus)
class BusAdmin(admin.ModelAdmin):
    list_display = (
        'bus_code',
        'registration_number',
        'name',
        'assigned_route',
        'assigned_driver',
        'total_capacity',
        'status',
    )
    list_filter = ('status', 'assigned_route', 'is_active')
    search_fields = ('bus_code', 'registration_number', 'name')


@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ('bus', 'seat_code', 'row_number', 'col_label', 'seat_type', 'status')
    list_filter = ('bus', 'status')
