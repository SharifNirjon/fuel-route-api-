"""HTTP endpoint for planning a trip's route and fuel stops."""

import hashlib
import time

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import exception_handler

from routing.serializers import TripRequestSerializer
from routing.services.optimizer import InfeasibleRoute
from routing.services.places import InvalidLocation, PlaceNotFound, parse_location
from routing.services.routing_client import NoRouteFound, RoutingError
from routing.services.stations import NoStationNearStart
from routing.services.trip_planner import SameStartAndFinish, plan_trip

# Known failures: HTTP status, error code, and a fixed message (None = the error's own).
ERRORS = {
    InvalidLocation: (400, "invalid_input", None),
    SameStartAndFinish: (400, "invalid_input", None),
    PlaceNotFound: (404, "place_not_found", None),
    NoRouteFound: (422, "no_route", None),
    InfeasibleRoute: (422, "no_fuel_plan", None),
    NoStationNearStart: (422, "no_fuel_plan", None),
    # Raw network errors name internal hosts, so users get a plain message instead.
    RoutingError: (
        502, "routing_unavailable", "The routing service is unavailable. Try again later."
    ),
}
TRIP_ID_LENGTH = 16


def error_response(status: int, code: str, message: str) -> Response:
    """Return an error in the API's {"error": {"code", "message"}} form."""
    return Response({"error": {"code": code, "message": message}}, status=status)


def known_error_response(error: Exception) -> Response:
    """Return the error response that ERRORS defines for a known failure."""
    status, code, message = next(
        value for kind, value in ERRORS.items() if isinstance(error, kind)
    )
    return error_response(status, code, message or str(error))


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    """Put DRF's own errors (bad JSON, wrong method) in the API's error form."""
    response = exception_handler(exc, context)
    if response is not None:
        code = "invalid_input" if response.status_code == 400 else exc.default_code
        response.data = {"error": {"code": code, "message": str(exc.detail)}}
    return response


def invalid_input_response(errors: dict) -> Response:
    """Return a 400 response listing each invalid field."""
    message = "; ".join(f"{field}: {' '.join(problems)}" for field, problems in errors.items())
    return error_response(400, "invalid_input", message)


def make_trip_id(start_text: str, finish_text: str) -> str:
    """Return a short id that is the same for every spelling of the same trip."""
    key = f"{parse_location(start_text)}|{parse_location(finish_text)}"
    return hashlib.sha1(key.encode()).hexdigest()[:TRIP_ID_LENGTH]


@api_view(["GET", "POST"])
def plan_route(request: Request) -> Response:
    """Plan a trip from "start" to "finish", sent as JSON (POST) or query parameters (GET)."""
    started = time.perf_counter()
    data = request.data if request.method == "POST" else request.query_params
    serializer = TripRequestSerializer(data=data)
    if not serializer.is_valid():
        return invalid_input_response(serializer.errors)
    start, finish = serializer.validated_data["start"], serializer.validated_data["finish"]
    try:
        trip_id = make_trip_id(start, finish)
        plan = cache.get(trip_id)
        cached = plan is not None
        if not cached:
            plan = plan_trip(start, finish)
            cache.set(trip_id, plan)
    except tuple(ERRORS) as error:
        return known_error_response(error)
    # meta describes this request, so it is added after the cache, never stored in it.
    return Response({
        **plan,
        "map_url": request.build_absolute_uri(f"/map/{trip_id}/"),
        "meta": {
            "routing_calls": 0 if cached else 1,
            "cached": cached,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        },
    })


def trip_map(request: HttpRequest, trip_id: str) -> HttpResponse:
    """Show a planned trip on a map, read from the cache the API filled."""
    # Reading the cache only keeps this page free: it never makes a routing call.
    plan = cache.get(trip_id)
    if plan is None:
        return render(request, "routing/map_expired.html", status=404)
    return render(request, "routing/map.html", {"plan": plan})
