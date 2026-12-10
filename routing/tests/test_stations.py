"""Tests for finding corridor stations and giving them mile markers."""

import random
from decimal import Decimal
from math import cos, radians, sin

from django.test import SimpleTestCase, TestCase

from routing.models import Station
from routing.services.routing_client import Route
from routing.services.stations import (
    MILES_PER_DEGREE,
    NoStationNearStart,
    StationPoint,
    clear_cache,
    corridor_stations,
    cumulative_miles,
    distance_to_segment,
    load_points,
    stations_for_route,
    thin_route,
)

RANDOM_SEED = 7
# A straight route along latitude 40 from longitude -100 to -99 (about 53 miles).
STRAIGHT_ROUTE = [(-100 + step / 10, 40.0) for step in range(11)]


def miles_north(miles: float) -> float:
    """Return the latitude that lies the given miles north of latitude 40."""
    return 40.0 + miles / MILES_PER_DEGREE


def point(pk: int, lat: float, lon: float, price: str = "3.000") -> StationPoint:
    """Return a station point with a Decimal price."""
    return StationPoint(pk, lat, lon, Decimal(price))


def brute_force(points: list[StationPoint], coords: list, corridor_miles: float) -> dict:
    """Return {pk: mile} by checking every station against every segment."""
    along = cumulative_miles(coords)
    found = {}
    for station in points:
        best = None
        for index in range(len(coords) - 1):
            miles, position = distance_to_segment(
                station.lat, station.lon, coords[index], coords[index + 1]
            )
            if best is None or miles < best[0]:
                best = (miles, index, position)
        miles, index, position = best
        if miles <= corridor_miles:
            found[station.pk] = along[index] + position * (along[index + 1] - along[index])
    return found


class CorridorStationsTests(SimpleTestCase):
    """Tests for the pure corridor search, with no database."""

    def test_only_stations_within_the_corridor_are_kept(self) -> None:
        """On the route and 5 miles off are kept; 15 miles off is not."""
        points = [
            point(1, 40.0, -99.5),
            point(2, miles_north(5), -99.5),
            point(3, miles_north(15), -99.5),
        ]
        found = corridor_stations(points, STRAIGHT_ROUTE, 10)
        self.assertEqual([station.pk for station, _ in found], [1, 2])

    def test_mid_route_station_is_about_half_way(self) -> None:
        """A station at the middle of a straight route is half the line's length along."""
        [(_, mile)] = corridor_stations([point(1, 40.0, -99.5)], STRAIGHT_ROUTE, 10)
        self.assertAlmostEqual(mile, cumulative_miles(STRAIGHT_ROUTE)[-1] / 2, places=3)

    def test_station_across_a_cell_boundary_is_found(self) -> None:
        """Latitude 40.0 is a cell edge; a station just south of it, 4 miles off, is found."""
        route = [(-100.0, 40.04), (-99.0, 40.04)]
        found = corridor_stations([point(1, 39.99, -99.5)], route, 10)
        self.assertEqual(len(found), 1)

    def test_grid_matches_brute_force(self) -> None:
        """On random data the grid finds the same stations and miles as checking everything."""
        rng = random.Random(RANDOM_SEED)
        route = [(-100.0, 40.0)]
        for _ in range(199):
            lon, lat = route[-1]
            route.append((lon + rng.uniform(0, 0.05), lat + rng.uniform(-0.04, 0.04)))
        points = [
            point(pk, rng.uniform(39, 41), rng.uniform(-100.5, -94.5)) for pk in range(300)
        ]
        expected = brute_force(points, route, 10)
        found = {station.pk: mile for station, mile in corridor_stations(points, route, 10)}
        self.assertGreater(len(expected), 20)  # The data must actually exercise the corridor.
        self.assertEqual(found.keys(), expected.keys())
        for pk, mile in expected.items():
            self.assertAlmostEqual(found[pk], mile, delta=0.001)


def smooth_random_route(rng: random.Random, steps: int, step_miles: float) -> list:
    """Return a dense, gently curving (lon, lat) line, like a highway from OSRM."""
    lon, lat, heading = -100.0, 40.0, 0.0
    route = [(lon, lat)]
    for _ in range(steps):
        heading += rng.uniform(-0.03, 0.03)
        lon += step_miles * cos(heading) / (MILES_PER_DEGREE * cos(radians(lat)))
        lat += step_miles * sin(heading) / MILES_PER_DEGREE
        route.append((lon, lat))
    return route


class ThinRouteTests(SimpleTestCase):
    """Tests for thinning a dense route line before the corridor search."""

    def test_keeps_both_ends_and_reduces_a_dense_line(self) -> None:
        """A point every 0.05 miles becomes about one every half mile, ends kept."""
        dense = smooth_random_route(random.Random(RANDOM_SEED), 2000, 0.05)
        thinned = thin_route(dense)
        self.assertEqual((thinned[0], thinned[-1]), (dense[0], dense[-1]))
        self.assertLess(len(thinned), len(dense) / 8)

    def test_thinning_does_not_change_the_corridor(self) -> None:
        """Same stations as the full line, apart from ones within 0.1 miles of the edge."""
        rng = random.Random(RANDOM_SEED)
        dense = smooth_random_route(rng, 3000, 0.05)
        lons, lats = [lon for lon, _ in dense], [lat for _, lat in dense]
        points = [
            point(pk, rng.uniform(min(lats) - 0.25, max(lats) + 0.25),
                  rng.uniform(min(lons) - 0.25, max(lons) + 0.25))
            for pk in range(500)
        ]

        def pks(coords: list, corridor: float) -> set[int]:
            """Return the ids of stations within the corridor of a line."""
            return {station.pk for station, _ in corridor_stations(points, coords, corridor)}

        surely_inside, maybe_inside = pks(dense, 9.9), pks(dense, 10.1)
        thinned = pks(thin_route(dense), 10)
        self.assertGreater(len(surely_inside), 30)  # The data must exercise the corridor.
        self.assertLessEqual(surely_inside, thinned)
        self.assertLessEqual(thinned, maybe_inside)


class StationsForRouteTests(TestCase):
    """Tests for reading stations from the database and preparing them for the optimizer."""

    def setUp(self) -> None:
        """Start every test with an empty station cache."""
        clear_cache()
        self.addCleanup(clear_cache)

    def add_station(self, opis_id: int, lon: float | None, price: str) -> Station:
        """Save a station on latitude 40 (or without coordinates when lon is None)."""
        return Station.objects.create(
            opis_id=opis_id, name=f"Stop {opis_id}", address="Hwy", city="Town", state="KS",
            price_per_gallon=Decimal(price),
            latitude=None if lon is None else 40.0, longitude=lon,
        )

    def test_stations_without_coordinates_are_ignored(self) -> None:
        """Only geocoded stations are loaded."""
        kept = self.add_station(1, -99.5, "3.000")
        self.add_station(2, None, "3.000")
        self.assertEqual([p.pk for p in load_points()], [kept.pk])

    def test_cheapest_near_start_becomes_mile_zero_once(self) -> None:
        """The cheapest station in the first 50 miles moves to mile 0 and is not repeated."""
        # The route is scaled to twice its line length, so the markers double too.
        dearer = self.add_station(1, -99.9, "3.500")    # About 11 miles in.
        cheapest = self.add_station(2, -99.6, "3.200")  # About 42 miles in.
        far = self.add_station(3, -99.0, "2.900")       # At the end: about 106 miles.
        line_length = cumulative_miles(STRAIGHT_ROUTE)[-1]
        stations = stations_for_route(Route(line_length * 2, STRAIGHT_ROUTE))

        self.assertEqual([s.id for s in stations], [cheapest.pk, dearer.pk, far.pk])
        self.assertEqual(stations[0].mile, 0)
        self.assertEqual(stations[0].price, Decimal("3.200"))
        miles = [s.mile for s in stations]
        self.assertEqual(miles, sorted(miles))
        # Scaled to distance_miles: the station at the route's end sits at the trip length.
        self.assertAlmostEqual(stations[-1].mile, line_length * 2, places=6)

    def test_no_station_near_start_raises(self) -> None:
        """Stations only beyond 50 miles leave the empty tank with nowhere to fill."""
        self.add_station(1, -99.0, "3.000")
        with self.assertRaises(NoStationNearStart):
            stations_for_route(Route(cumulative_miles(STRAIGHT_ROUTE)[-1], STRAIGHT_ROUTE))
