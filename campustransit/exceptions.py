"""Custom DRF exception handler for consistent JSON error responses."""
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        detail = response.data
        if isinstance(detail, dict) and 'detail' in detail:
            message = str(detail['detail'])
            errors = detail
        elif isinstance(detail, list):
            message = '; '.join(str(item) for item in detail)
            errors = detail
        else:
            message = 'Request validation failed.'
            errors = detail
        response.data = {
            'ok': False,
            'error': message,
            'details': errors,
            'status_code': response.status_code,
        }
    return response
