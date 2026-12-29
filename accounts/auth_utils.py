"""Role-specific authentication:
- Student: College Email OR Student ID + Password
- Driver: Mobile Number + Password
- Head of Bus Department: Admin Email + Password
"""
from django.contrib.auth import authenticate, get_user_model
from .models import StudentProfile, User

UserModel = get_user_model()


def normalize_phone_digits(phone: str) -> str:
    """Keep digits only; compare last 10 digits so +91 formatting never breaks login."""
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def find_driver_by_mobile(mobile: str):
    target = normalize_phone_digits(mobile)
    if len(target) < 10:
        return None
    for user in UserModel.objects.filter(role=User.Role.DRIVER):
        if normalize_phone_digits(user.phone) == target:
            return user
    return None


def authenticate_by_role(request, role: str, identifier: str, password: str):
    """
    Enforce per-role credential type:
      - STUDENT: College Email OR Student ID + Password
      - DRIVER: Mobile Number + Password
      - ADMIN (Head of Bus Department): Admin Email + Password
    Returns (user, error_message).
    """
    ident = (identifier or '').strip()
    role = (role or User.Role.STUDENT).upper()
    if role not in (User.Role.STUDENT, User.Role.DRIVER, User.Role.ADMIN):
        return None, 'Please select a valid role.'

    if not ident or not password:
        return None, 'Please enter both credentials.'

    if role == User.Role.DRIVER:
        digits = normalize_phone_digits(ident)
        if len(digits) < 10:
            return None, 'Drivers must sign in using their registered 10-digit mobile number.'
        candidate = find_driver_by_mobile(ident)
        if candidate is None:
            return None, 'No driver account found for this mobile number.'
        user = authenticate(request, username=candidate.username, password=password)
        if user is None:
            return None, 'Incorrect mobile number or password.'
        if not user.is_active:
            return None, 'This driver account has been deactivated.'
        return user, None

    if role == User.Role.STUDENT:
        if '@' in ident:
            candidate = UserModel.objects.filter(email__iexact=ident).first()
            if candidate is None:
                return None, 'No student account found for this email address.'
        else:
            profile = StudentProfile.objects.select_related('user').filter(student_id__iexact=ident).first()
            candidate = profile.user if profile else None
            if candidate is None:
                return None, 'No student account found for this Student ID.'

        if not candidate.is_student:
            return None, 'Please select the matching role tab to sign in.'

        user = authenticate(request, username=candidate.username, password=password)
        if user is None:
            return None, 'Incorrect email/Student ID or password.'
        if not user.is_active:
            return None, 'This student account has been deactivated.'
        return user, None

    # Head of Bus Department: Admin Email + Password
    if '@' not in ident:
        return None, 'Head of Bus Department must sign in using their registered email address.'

    candidate = UserModel.objects.filter(email__iexact=ident).first()
    if candidate is None:
        return None, 'No account found for this email address.'
    if not candidate.is_admin_role:
        return None, 'This email does not belong to the Head of Bus Department.'

    user = authenticate(request, username=candidate.username, password=password)
    if user is None:
        return None, 'Incorrect email address or password.'
    if not user.is_active:
        return None, 'This account has been deactivated.'
    return user, None
