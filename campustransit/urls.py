from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('api/accounts/', include('accounts.api_urls')),
    path('api/routes/', include('routes.api_urls')),
    path('api/buses/', include('buses.api_urls')),
    path('api/seats/', include('seats.api_urls')),
    path('api/trips/', include('trips.api_urls')),
    path('api/tracking/', include('tracking.api_urls')),
    path('', include('dashboard.urls')),
]
