from django.contrib import admin
from .models import BookingHistory, SeatOccupancy, SeatReservation


@admin.register(SeatOccupancy)
class SeatOccupancyAdmin(admin.ModelAdmin):
    list_display = ('bus', 'total_seats', 'occupied_seats', 'reserved_seats', 'available_seats', 'source', 'updated_at')


@admin.register(SeatReservation)
class SeatReservationAdmin(admin.ModelAdmin):
    list_display = ('booking_code', 'student', 'bus', 'route', 'seat', 'pickup_stop', 'destination_stop', 'journey_date', 'status', 'created_at')
    list_filter = ('status', 'journey_date', 'bus')
    search_fields = ('booking_code', 'student__student_id', 'bus__bus_code')


@admin.register(BookingHistory)
class BookingHistoryAdmin(admin.ModelAdmin):
    list_display = ('reservation', 'action', 'actor', 'note', 'created_at')
    list_filter = ('action',)
