"""Plan a whole trip: route, fuel stops and costs, as plain JSON-ready data."""

from decimal import ROUND_HALF_UP, Decimal

from routing.models import Station
from routing.services.optimizer import Purchase, plan_fuel
from routing.services.places import find_place
from routing.services.routing_client import get_route
from routing.services.stations import stations_for_route

MAX_GEOJSON_POINTS = 2000
CENTS = Decimal("0.01")
TENTHS_OF_CENT = Decimal("0.001")


class SameStartAndFinish(ValueError):
    """The start and finish are the same place."""


def plan_trip(start_text: str, finish_text: str) -> dict:
    """Return the route, fuel stops and total cost for a trip between two US cities."""
    start, finish = find_place(start_text), find_place(finish_text)
    if start.pk == finish.pk:
        raise SameStartAndFinish("Start and finish must be different places")
    route = get_route(start, finish)
    plan = plan_fuel(route.distance_miles, stations_for_route(route))
    return {
        "distance_miles": round(route.distance_miles, 1),
        "total_gallons": as_text(plan.total_gallons, CENTS),
        "total_fuel_cost_usd": as_text(plan.total_cost, CENTS),
        "fuel_stops": describe_stops(plan.purchases),
        "route_geojson": {
            "type": "LineString",
            "coordinates": [[lon, lat] for lon, lat in thin_line(route.coordinates)],
        },
    }


def describe_stops(purchases: list[Purchase]) -> list[dict]:
    """Return each purchase with its station's real name and location."""
    # One query for all stops instead of one per stop.
    rows = Station.objects.in_bulk([purchase.station.id for purchase in purchases])
    return [describe_stop(purchase, rows[purchase.station.id]) for purchase in purchases]


def describe_stop(purchase: Purchase, station: Station) -> dict:
    """Return one fuel stop as JSON-ready data."""
    return {
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "lat": station.latitude,
        "lon": station.longitude,
        "mile_marker": round(purchase.station.mile, 1),
        "price_per_gallon": as_text(purchase.station.price, TENTHS_OF_CENT),
        "gallons": as_text(purchase.gallons, CENTS),
        "cost_usd": as_text(purchase.cost, CENTS),
    }


def as_text(value: Decimal, step: Decimal) -> str:
    """Round a Decimal to the given step and return it as text, e.g. "3.200"."""
    return str(value.quantize(step, rounding=ROUND_HALF_UP))


def thin_line(coords: list[tuple[float, float]], max_points: int = MAX_GEOJSON_POINTS) -> list:
    """Keep at most max_points evenly spaced points, always the first and the last."""
    if len(coords) <= max_points:
        return list(coords)
    step = (len(coords) - 1) / (max_points - 1)
    return [coords[round(index * step)] for index in range(max_points)]
