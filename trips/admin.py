from django.contrib import admin
from .models import StudentJourney, Trip


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = ('bus', 'route', 'driver', 'shift', 'scheduled_start', 'status', 'is_simulation')
    list_filter = ('status', 'shift', 'is_simulation')


@admin.register(StudentJourney)
class StudentJourneyAdmin(admin.ModelAdmin):
    list_display = ('student', 'bus', 'pickup_stop', 'destination_stop', 'seat_code', 'status', 'updated_at')
    list_filter = ('status',)
