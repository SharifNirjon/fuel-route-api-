"""Find fuel stations near a route and give each one a mile marker for the optimizer."""

from collections import defaultdict, namedtuple
from collections.abc import Iterable
from functools import cache
from math import asin, cos, floor, hypot, pi, radians, sin, sqrt

from routing.models import Station
from routing.services import optimizer
from routing.services.routing_client import Route

CORRIDOR_MILES = 10
START_WINDOW_MILES = 50
THIN_ROUTE_MILES = 0.5
CELL_DEGREES = 0.5
EARTH_RADIUS_MILES = 3958.8
MILES_PER_DEGREE = EARTH_RADIUS_MILES * pi / 180

StationPoint = namedtuple("StationPoint", "pk lat lon price")
Cell = tuple[int, int]


class NoStationNearStart(Exception):
    """No fuel station lies near the start of the route, so the empty tank cannot be filled."""


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance in miles between two points."""
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(a))


def cumulative_miles(coords: list[tuple[float, float]]) -> list[float]:
    """Return the distance along the (lon, lat) line from its start to each point."""
    totals = [0.0]
    for (lon1, lat1), (lon2, lat2) in zip(coords, coords[1:]):
        totals.append(totals[-1] + haversine_miles(lat1, lon1, lat2, lon2))
    return totals


def thin_route(
    coords: list[tuple[float, float]], min_miles: float = THIN_ROUTE_MILES
) -> list[tuple[float, float]]:
    """Keep the first point, then only points min_miles past the last kept one, and the last."""
    kept = [coords[0]]
    for lon, lat in coords[1:-1]:
        last_lon, last_lat = kept[-1]
        # Flat-earth distance is plenty to judge spacing and far cheaper than haversine.
        dx = (lon - last_lon) * MILES_PER_DEGREE * cos(radians(last_lat))
        dy = (lat - last_lat) * MILES_PER_DEGREE
        if dx * dx + dy * dy >= min_miles * min_miles:
            kept.append((lon, lat))
    kept.append(coords[-1])
    return kept


def distance_to_segment(
    lat: float, lon: float, start: tuple[float, float], end: tuple[float, float]
) -> tuple[float, float]:
    """Return (miles to the segment, position along it from 0 to 1) for a point."""
    # Over a few miles the earth is flat enough: scale degrees to miles, with
    # longitude shrunk by cos(latitude) because meridians meet at the poles.
    x_scale = MILES_PER_DEGREE * cos(radians((start[1] + end[1]) / 2))
    dx, dy = (end[0] - start[0]) * x_scale, (end[1] - start[1]) * MILES_PER_DEGREE
    px, py = (lon - start[0]) * x_scale, (lat - start[1]) * MILES_PER_DEGREE
    length_squared = dx * dx + dy * dy
    position = 0.0 if length_squared == 0 else (px * dx + py * dy) / length_squared
    position = min(1.0, max(0.0, position))
    return hypot(px - position * dx, py - position * dy), position


def grid_cell(lat: float, lon: float) -> Cell:
    """Return the grid cell that contains a point."""
    return floor(lat / CELL_DEGREES), floor(lon / CELL_DEGREES)


def bucket_segments(
    coords: list[tuple[float, float]], corridor_miles: float
) -> dict[Cell, list[int]]:
    """Map each grid cell to the segments that pass within corridor_miles of it."""
    lat_pad = corridor_miles / MILES_PER_DEGREE
    cells: dict[Cell, list[int]] = defaultdict(list)
    for index, ((lon1, lat1), (lon2, lat2)) in enumerate(zip(coords, coords[1:])):
        # A degree of longitude is shortest at the latitude farthest from the
        # equator, so pad with that one to never miss a nearby station.
        farthest_lat = max(abs(lat1), abs(lat2)) + lat_pad
        lon_pad = corridor_miles / (MILES_PER_DEGREE * cos(radians(farthest_lat)))
        low_row, low_col = grid_cell(min(lat1, lat2) - lat_pad, min(lon1, lon2) - lon_pad)
        high_row, high_col = grid_cell(max(lat1, lat2) + lat_pad, max(lon1, lon2) + lon_pad)
        for row in range(low_row, high_row + 1):
            for col in range(low_col, high_col + 1):
                cells[row, col].append(index)
    return cells


def closest_segment(
    point: StationPoint, segment_indexes: Iterable[int], coords: list[tuple[float, float]]
) -> tuple[float, int, float] | None:
    """Return (miles, segment index, position) of the nearest listed segment, or None."""
    best = None
    for index in segment_indexes:
        start, end = coords[index], coords[index + 1]
        miles, position = distance_to_segment(point.lat, point.lon, start, end)
        if best is None or miles < best[0]:
            best = (miles, index, position)
    return best


def corridor_stations(
    points: Iterable[StationPoint], route_coords: list[tuple[float, float]], corridor_miles: float
) -> list[tuple[StationPoint, float]]:
    """Return (station, mile along the line) for stations within the corridor, by mile."""
    along = cumulative_miles(route_coords)
    segments_by_cell = bucket_segments(route_coords, corridor_miles)
    found = []
    for point in points:
        # Every segment within the corridor of this station is bucketed in its cell.
        nearby = segments_by_cell.get(grid_cell(point.lat, point.lon), ())
        best = closest_segment(point, nearby, route_coords)
        if best is not None and best[0] <= corridor_miles:
            _, index, position = best
            found.append((point, along[index] + position * (along[index + 1] - along[index])))
    return sorted(found, key=lambda item: item[1])


@cache
def load_points() -> tuple[StationPoint, ...]:
    """Return every geocoded station, read from the database once per process."""
    geocoded = Station.objects.filter(latitude__isnull=False, longitude__isnull=False)
    rows = geocoded.values_list("pk", "latitude", "longitude", "price_per_gallon")
    return tuple(StationPoint(*row) for row in rows)


def clear_cache() -> None:
    """Forget the cached stations, so the next call reads the database again."""
    load_points.cache_clear()


def stations_for_route(route: Route) -> list[optimizer.Station]:
    """Return the optimizer's stations for a route, with the start station at mile 0."""
    # City streets can have a point every few metres; a point every half mile is
    # enough to find stations within 10 miles and makes the search about 7x faster.
    # Trade-off: mile markers can move by up to a few miles (cents on the total),
    # which is within the error of placing each station at its city's centre.
    coords = thin_route(route.coordinates)
    found = corridor_stations(load_points(), coords, CORRIDOR_MILES)
    # The summed line is slightly shorter than the road OSRM measured, because
    # straight segments cut corners. Scaling makes the last point land exactly
    # on distance_miles, so markers agree with the trip length the planner uses.
    line_length = cumulative_miles(coords)[-1]
    scale = route.distance_miles / line_length if line_length else 1.0
    marked = [(point, mile * scale) for point, mile in found]

    # The tank starts empty, so the trip begins by filling up at the cheapest
    # station in the first START_WINDOW_MILES. We treat it as being at mile 0:
    # the short drive to it, like every detour off the route, is ignored.
    near_start = [item for item in marked if item[1] <= START_WINDOW_MILES]
    if not near_start:
        raise NoStationNearStart(
            f"No fuel station within {CORRIDOR_MILES} miles of the road in the first "
            f"{START_WINDOW_MILES} miles of the route, so the empty tank cannot be filled."
        )
    first, _ = min(near_start, key=lambda item: (item[0].price, item[1]))
    stations = [optimizer.Station(0.0, first.price, first.pk)]
    stations += [
        optimizer.Station(mile, point.price, point.pk)
        for point, mile in marked
        if point.pk != first.pk
    ]
    return stations
