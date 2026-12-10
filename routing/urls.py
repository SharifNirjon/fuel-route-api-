"""URL routes for the routing app: the API and the trip map page."""

from django.urls import path

from routing import views

urlpatterns = [
    path("api/v1/route/", views.plan_route, name="plan-route"),
    path("map/<slug:trip_id>/", views.trip_map, name="trip-map"),
]
