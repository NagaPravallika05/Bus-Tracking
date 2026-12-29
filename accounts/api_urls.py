from django.urls import path
from . import api_views

urlpatterns = [
    path('login/', api_views.LoginAPIView.as_view(), name='api_login'),
    path('logout/', api_views.LogoutAPIView.as_view(), name='api_logout'),
    path('me/', api_views.MeAPIView.as_view(), name='api_me'),
    path('students/', api_views.StudentListAPIView.as_view(), name='api_students'),
    path('drivers/', api_views.DriverListAPIView.as_view(), name='api_drivers'),
]
