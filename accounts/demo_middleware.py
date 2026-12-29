"""Server-side sandbox middleware preventing Client Demo users from modifying real college data."""
from django.contrib import messages
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect

from .demo import is_demo_head, is_demo_user

SAFE_API_POST_EXEMPT = (
    '/api/accounts/logout/',
)

DEMO_ADMIN_READONLY_MSG = (
    'Read-only in Client Demo Mode: real college records, buses, routes, and settings cannot be modified.'
)


class ClientDemoGuardMiddleware:
    """Enforce strict server-side boundaries for all synthetic Client Demo accounts."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.is_client_demo = False
        user = getattr(request, 'user', None)
        path = request.path or '/'

        if is_demo_user(user):
            request.is_client_demo = True

            # 1. No demo account (including Demo Dept Head) may ever access Django Admin.
            if path.startswith('/django-admin/'):
                return HttpResponseForbidden('Django Admin is disabled in Client Demo Mode.')

            is_write = request.method in ('POST', 'PUT', 'PATCH', 'DELETE')

            # 2. Demo Head of Bus Department is strictly read-only across all admin & API writes.
            if is_demo_head(user) and is_write:
                if path.startswith('/api/') and not path.startswith(SAFE_API_POST_EXEMPT):
                    return JsonResponse(
                        {'ok': False, 'error': DEMO_ADMIN_READONLY_MSG},
                        status=403,
                    )
                if path.startswith('/admin-panel/'):
                    messages.warning(request, DEMO_ADMIN_READONLY_MSG)
                    return redirect(path)

            # 3. Demo students cannot edit the shared demo profile identity or submit real admin actions.
            if user.is_student and is_write and path.startswith('/profile/'):
                action = request.POST.get('action', '')
                if action != 'request_pickup_change':
                    messages.warning(
                        request,
                        'Demo profile details are read-only so other clients can keep using this sandbox.',
                    )
                    return redirect('student_profile')

            # 4. Demo drivers may only run Simulation Mode GPS updates (never pollute real GPS stream).
            if user.is_driver and is_write and path.startswith('/api/trips/start/'):
                import json
                try:
                    body = json.loads(request.body.decode('utf-8') or '{}')
                except Exception:
                    body = {}
                if body.get('is_simulation') is False:
                    return JsonResponse(
                        {
                            'ok': False,
                            'error': 'Client Demo Driver supports Simulation Mode only (Real GPS disabled in demo sandbox).',
                        },
                        status=403,
                    )

        return self.get_response(request)
