from django.contrib import admin
from .models import BusStop, Route, RouteStop, TransitConfig, TransportFee


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 1
    ordering = ('sequence_order',)


@admin.register(BusStop)
class BusStopAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'village_town', 'latitude', 'longitude', 'is_verified', 'is_active')
    list_filter = ('is_verified', 'is_active', 'district')
    search_fields = ('code', 'name', 'village_town', 'landmark')


@admin.register(Route)
class RouteAdmin(admin.ModelAdmin):
    list_display = ('route_code', 'name', 'start_location', 'destination', 'annual_transport_fee', 'is_active')
    search_fields = ('route_code', 'name', 'start_location', 'destination')
    inlines = [RouteStopInline]


@admin.register(TransportFee)
class TransportFeeAdmin(admin.ModelAdmin):
    list_display = ('academic_year', 'stop', 'route', 'amount', 'is_active')
    list_filter = ('academic_year', 'is_active')
    search_fields = ('stop__name', 'route__route_code')


@admin.register(TransitConfig)
class TransitConfigAdmin(admin.ModelAdmin):
    list_display = ('college_name', 'college_latitude', 'college_longitude', 'pickup_match_radius_km')
