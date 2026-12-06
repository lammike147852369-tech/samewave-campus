from django.utils.deprecation import MiddlewareMixin


class AdminFrameOptionsMiddleware(MiddlewareMixin):
    """Allow SimpleUI's same-origin tabs while keeping other views protected."""

    def process_response(self, request, response):
        match = getattr(request, 'resolver_match', None)
        if match and match.namespace == 'admin':
            response['X-Frame-Options'] = 'SAMEORIGIN'
        return response
