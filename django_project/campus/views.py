from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@never_cache
@require_GET
def index(request):
    return render(request, 'campus/index.html')


@never_cache
@require_GET
def health(request):
    # Liveness only. Never expose secrets, user data or database connection details.
    return JsonResponse({'status': 'ok', 'service': 'campus-django', 'scope': 'p0-integration'})
