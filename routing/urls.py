"""URL routes for the routing app."""

from django.urls import path

from routing import views

urlpatterns = [
    path("api/v1/route/", views.plan_route, name="plan-route"),
]
