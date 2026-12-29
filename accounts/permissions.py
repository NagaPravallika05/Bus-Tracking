from functools import wraps
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from rest_framework import permissions


class IsAdminRole(permissions.BasePermission):
    message = 'Administrator access is required.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_admin_role)


class IsDriverRole(permissions.BasePermission):
    message = 'Driver access is required.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_driver)


class IsStudentRole(permissions.BasePermission):
    message = 'Student access is required.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_student)


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user.is_admin_role


class IsAssignedDriverOrAdmin(permissions.BasePermission):
    """Allow edits only by admins or the driver assigned to the target bus."""

    message = 'Only the assigned driver or an administrator can modify this bus.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_admin_role:
            return True
        if not user.is_driver:
            return False
        driver_profile = getattr(user, 'driver_profile', None)
        if not driver_profile:
            return False
        bus = obj if hasattr(obj, 'assigned_driver_id') else getattr(obj, 'bus', None)
        if bus is None:
            return False
        return bus.assigned_driver_id == driver_profile.id


def role_required(*roles):
    """View decorator enforcing authenticated user role membership."""
    allowed = set(roles)

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.is_superuser and 'ADMIN' in allowed:
                return view_func(request, *args, **kwargs)
            if request.user.role not in allowed:
                raise PermissionDenied('You do not have permission to view this page.')
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
