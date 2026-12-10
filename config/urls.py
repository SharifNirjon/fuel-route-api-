"""Root URL routes: the admin site and the routing app's API."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('routing.urls')),
]
