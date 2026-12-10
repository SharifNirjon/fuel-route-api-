"""Client that gets a driving route from an OSRM server in one HTTP call.

The public OSRM demo server allows at most 1 request per second and is for light
use only, so later steps cache results and make one call per trip.
"""

from dataclasses import dataclass

import requests
from django.conf import settings

from routing.models import Place

METRES_PER_MILE = 1609.344
# One session per process keeps the HTTPS connection open between trips, so
# later calls skip the connection and TLS handshake.
SESSION = requests.Session()


@dataclass(frozen=True)
class Route:
    """A driving route: its length in miles and its line of points.

    coordinates are (longitude, latitude) pairs, the order OSRM and GeoJSON use.
    """

    distance_miles: float
    coordinates: list[tuple[float, float]]


class RoutingError(Exception):
    """The routing server failed or sent an answer we cannot use."""


class NoRouteFound(Exception):
    """The routing server found no road route between the two places."""


def get_route(start: Place, finish: Place) -> Route:
    """Return the driving route from start to finish."""
    return parse_response(request_route(start, finish))


def request_route(start: Place, finish: Place) -> requests.Response:
    """Send the single GET request to OSRM, with a timeout and User-Agent."""
    # OSRM wants longitude before latitude.
    points = f"{start.longitude},{start.latitude};{finish.longitude},{finish.latitude}"
    try:
        return SESSION.get(
            f"{settings.OSRM_BASE_URL}/route/v1/driving/{points}",
            params={"overview": "full", "geometries": "geojson"},
            headers={"User-Agent": settings.ROUTING_USER_AGENT},
            timeout=settings.OSRM_TIMEOUT_SECONDS,
        )
    except requests.RequestException as error:
        raise RoutingError(f"Could not reach the routing server: {error}") from error


def parse_response(response: requests.Response) -> Route:
    """Turn an OSRM response into a Route, or raise the matching error."""
    try:
        data = response.json()
    except ValueError as error:
        raise RoutingError(
            f"Routing server sent invalid JSON (HTTP {response.status_code})"
        ) from error
    # OSRM reports NoRoute with an error status, so check it before the status.
    if isinstance(data, dict) and data.get("code") == "NoRoute":
        raise NoRouteFound("No driving route connects these two places")
    if response.status_code != 200:
        raise RoutingError(f"Routing server answered HTTP {response.status_code}")
    return route_from_json(data)


def route_from_json(data: dict) -> Route:
    """Read distance and line from an OSRM "Ok" answer, checking its shape."""
    try:
        if data["code"] != "Ok":
            raise RoutingError(f"Routing server answered code {data['code']!r}")
        route = data["routes"][0]
        coordinates = [(float(lon), float(lat)) for lon, lat in route["geometry"]["coordinates"]]
        distance_miles = float(route["distance"]) / METRES_PER_MILE
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise RoutingError("Routing server sent an unexpected response") from error
    if len(coordinates) < 2:
        raise RoutingError("Routing server sent a route with fewer than two points")
    return Route(distance_miles, coordinates)
