from django.contrib.auth import login, logout
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .auth_utils import authenticate_by_role
from .models import DriverProfile, StudentProfile, User
from .permissions import IsAdminRole
from .serializers import DriverProfileSerializer, StudentProfileSerializer, UserSerializer


class LoginAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        role = (request.data.get('role') or User.Role.STUDENT).upper()
        identifier = (
            request.data.get('identifier')
            or request.data.get('email')
            or request.data.get('student_id')
            or request.data.get('mobile')
            or ''
        ).strip()
        password = request.data.get('password') or ''
        remember = bool(request.data.get('remember_me', False))

        user, error = authenticate_by_role(request, role, identifier, password)
        if error:
            return Response({'ok': False, 'error': error}, status=status.HTTP_401_UNAUTHORIZED)

        login(request, user)
        request.session.set_expiry(60 * 60 * 24 * 30 if remember else 0)
        return Response({
            'ok': True,
            'user': UserSerializer(user).data,
            'redirect_url': user.get_home_url(),
        })


class LogoutAPIView(APIView):
    def post(self, request):
        logout(request)
        return Response({'ok': True})


class MeAPIView(APIView):
    def get(self, request):
        data = UserSerializer(request.user).data
        if request.user.is_student and hasattr(request.user, 'student_profile'):
            data['student_profile'] = StudentProfileSerializer(request.user.student_profile).data
        elif request.user.is_driver and hasattr(request.user, 'driver_profile'):
            data['driver_profile'] = DriverProfileSerializer(request.user.driver_profile).data
        return Response({'ok': True, 'user': data})


class StudentListAPIView(generics.ListAPIView):
    queryset = StudentProfile.objects.select_related(
        'user', 'default_pickup_stop', 'default_destination_stop'
    )
    serializer_class = StudentProfileSerializer
    permission_classes = [IsAdminRole]


class DriverListAPIView(generics.ListAPIView):
    queryset = DriverProfile.objects.select_related('user')
    serializer_class = DriverProfileSerializer
    permission_classes = [IsAdminRole]
