from django.urls import path
from . import views
from .api import api
from .frontend import frontend

app_name = 'campus'
urlpatterns = [
    path('', frontend, name='index'),
    path('_next/<path:asset>', lambda request, asset: frontend(request, '_next/' + asset)),
    path('backend/', views.index, name='backend'),
    path('api/v1/health/', views.health, name='health'),
    path('api/v1/<path:route>', api, name='api'),
]
