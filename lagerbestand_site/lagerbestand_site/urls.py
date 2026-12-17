"""URL configuration for the Lagerbestand site."""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from django.db import connection
from django.http import HttpResponse
from django.contrib.auth.decorators import login_required
from django.views.static import serve

def health(request):
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM core_balance LIMIT 1")
    return HttpResponse("OK")

urlpatterns = [
    path("health/",health),
    path("media/<path:path>",login_required(serve),{"document_root":settings.MEDIA_ROOT}),
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
]

