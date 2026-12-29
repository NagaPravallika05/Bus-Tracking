from django.contrib.auth import views as auth_views
from django.urls import path
from . import admin_views, driver_views, views

urlpatterns = [
    # Auth (Role-specific login + Forgot Password)
    path('login/', views.login_view, name='login'),
    path('demo/', views.demo_portal_view, name='demo_portal'),
    path('demo/enter/', views.demo_enter_view, name='demo_enter'),
    path('demo/exit/', views.demo_exit_view, name='demo_exit'),
    path('demo-login/<str:demo_role>/', views.demo_login_view, name='demo_login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('password-reset/', auth_views.PasswordResetView.as_view(
        template_name='auth/password_reset.html',
    ), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='auth/password_reset_done.html',
    ), name='password_reset_done'),
    path('password-reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='auth/password_reset_confirm.html',
    ), name='password_reset_confirm'),
    path('password-reset/complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='auth/password_reset_complete.html',
    ), name='password_reset_complete'),

    # Student Portal
    path('', views.home_redirect, name='student_dashboard'),
    path('student/', views.student_dashboard, name='student_home'),
    path('buses/', views.available_buses_view, name='available_buses'),
    path('seats/', views.seat_availability_view, name='seat_availability'),
    path('seats/<int:bus_id>/', views.seat_availability_view, name='seat_availability_bus'),
    path('bookings/', views.my_bookings_view, name='my_bookings'),
    path('bookings/<str:booking_code>/', views.booking_confirmation_view, name='booking_confirmation'),
    path('tracking/', views.live_tracking_view, name='live_tracking'),
    path('profile/', views.student_profile_view, name='student_profile'),

    # Driver Portal (Mobile-first)
    path('driver/', driver_views.driver_dashboard, name='driver_dashboard'),

    # Admin Console
    path('admin-panel/', admin_views.admin_overview, name='admin_overview'),
    path('admin-panel/students/', admin_views.admin_students, name='admin_students'),
    path('admin-panel/buses/', admin_views.admin_buses, name='admin_buses'),
    path('admin-panel/routes/', admin_views.admin_routes, name='admin_routes'),
    path('admin-panel/schedules/', admin_views.admin_schedules, name='admin_schedules'),
    path('admin-panel/bookings/', admin_views.admin_bookings, name='admin_bookings'),
    path('admin-panel/tracking/', admin_views.admin_tracking, name='admin_tracking'),
    path('admin-panel/reports/', admin_views.admin_reports, name='admin_reports'),
    path('admin-panel/settings/', admin_views.admin_settings, name='admin_settings'),
]
