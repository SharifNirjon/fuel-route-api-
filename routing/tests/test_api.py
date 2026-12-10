"""Tests for the route planning API, with the routing call always mocked."""

import re
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from routing.models import Place, Station
from routing.services.routing_client import NoRouteFound, Route, RoutingError
from routing.services.stations import clear_cache
from routing.services.trip_planner import thin_line

URL = "/api/v1/route/"
WEST_LON, LON_SPAN = -100.0, 20.0
# The mocked route runs east along latitude 40; its length is scaled to distance_miles.
LINE = [(WEST_LON + LON_SPAN * step / 100, 40.0) for step in range(101)]
TRIP = {"start": "Westfield, KS", "finish": "Eastfield, OH"}
MONEY = re.compile(r"^\d+\.\d{2}$")
PRICE = re.compile(r"^\d+\.\d{3}$")


@mock.patch("routing.services.trip_planner.get_route")
class RouteApiTests(APITestCase):
    """End-to-end tests of POST/GET /api/v1/route/ with a fake route."""

    def setUp(self) -> None:
        """Create the two cities and start with empty caches."""
        cache.clear()
        clear_cache()
        self.addCleanup(clear_cache)
        Place.objects.create(
            name="Westfield", name_key="westfield", state="KS", latitude=40.0, longitude=WEST_LON
        )
        Place.objects.create(
            name="Eastfield", name_key="eastfield", state="OH", latitude=40.0, longitude=-80.0
        )

    def add_station(self, mile: float, price: str, distance: float) -> Station:
        """Save a station on the route line at a given mile of a trip of this distance."""
        return Station.objects.create(
            opis_id=Station.objects.count() + 1, name=f"Stop at {mile}", address="I-70",
            city="Town", state="KS", price_per_gallon=Decimal(price),
            latitude=40.0, longitude=WEST_LON + LON_SPAN * mile / distance,
        )

    def post(self, data: dict = TRIP) -> dict:
        """POST a trip and return the parsed JSON body with its status code."""
        response = self.client.post(URL, data, format="json")
        return {"status": response.status_code, **response.json()}

    def test_short_trip_exact_result(self, get_route: mock.Mock) -> None:
        """300 miles with one start station: 30 gallons at that station's price."""
        get_route.return_value = Route(300.0, LINE)
        self.add_station(0, "3.459", 300)
        body = self.post()
        self.assertEqual(body["status"], 200)
        self.assertEqual(body["total_gallons"], "30.00")
        self.assertEqual(body["total_fuel_cost_usd"], "103.77")  # 30 x 3.459, rounded.
        self.assertEqual(len(body["fuel_stops"]), 1)

    def test_long_trip_invariants(self, get_route: mock.Mock) -> None:
        """Gallons match distance, costs add up, stops are ordered and never 500 miles apart."""
        get_route.return_value = Route(1200.0, LINE)
        stations = [(0, "3.50"), (250, "3.20"), (480, "3.60"), (700, "3.00"), (950, "3.40")]
        for mile, price in stations:
            self.add_station(mile, price, 1200)
        body = self.post()
        stops = body["fuel_stops"]
        self.assertEqual(Decimal(body["total_gallons"]), Decimal("120.00"))
        self.assertEqual(
            sum(Decimal(stop["cost_usd"]) for stop in stops), Decimal(body["total_fuel_cost_usd"])
        )
        miles = [stop["mile_marker"] for stop in stops]
        self.assertEqual(miles, sorted(miles))
        self.assertEqual(miles[0], 0)
        for here, there in zip(miles, miles[1:] + [body["distance_miles"]]):
            self.assertLessEqual(there - here, 500)

    def test_response_has_documented_keys_and_formats(self, get_route: mock.Mock) -> None:
        """Every documented key is present, and money is text with fixed decimals."""
        get_route.return_value = Route(300.0, LINE)
        self.add_station(0, "3.459", 300)
        body = self.post()
        self.assertEqual(
            set(body) - {"status"},
            {"distance_miles", "total_gallons", "total_fuel_cost_usd", "fuel_stops",
             "route_geojson", "map_url", "meta"},
        )
        [stop] = body["fuel_stops"]
        self.assertEqual(
            set(stop),
            {"name", "address", "city", "state", "lat", "lon", "mile_marker",
             "price_per_gallon", "gallons", "cost_usd"},
        )
        self.assertRegex(body["total_gallons"], MONEY)
        self.assertRegex(body["total_fuel_cost_usd"], MONEY)
        self.assertRegex(stop["gallons"], MONEY)
        self.assertRegex(stop["cost_usd"], MONEY)
        self.assertRegex(stop["price_per_gallon"], PRICE)
        self.assertEqual(body["route_geojson"]["type"], "LineString")
        self.assertTrue(body["map_url"].startswith("http://testserver/map/"))

    def test_repeated_trip_is_served_from_cache(self, get_route: mock.Mock) -> None:
        """The same trip, in any capitalization, makes one routing call in total."""
        get_route.return_value = Route(300.0, LINE)
        self.add_station(0, "3.459", 300)
        first = self.post()
        second = self.post()
        third = self.post({"start": "  westfield ,ks", "finish": "EASTFIELD, oh"})
        self.assertEqual(get_route.call_count, 1)
        self.assertEqual(first["meta"]["cached"], False)
        self.assertEqual(first["meta"]["routing_calls"], 1)
        for body in (second, third):
            self.assertEqual(body["meta"]["cached"], True)
            self.assertEqual(body["meta"]["routing_calls"], 0)
            self.assertEqual(body["total_fuel_cost_usd"], first["total_fuel_cost_usd"])

    def test_get_with_query_parameters_matches_post(self, get_route: mock.Mock) -> None:
        """A browser-friendly GET returns the same plan as POST."""
        get_route.return_value = Route(300.0, LINE)
        self.add_station(0, "3.459", 300)
        posted = self.post()
        fetched = self.client.get(URL, TRIP).json()
        posted.pop("meta"), posted.pop("status"), fetched.pop("meta")
        self.assertEqual(fetched, posted)

    def test_errors_have_status_and_code(self, get_route: mock.Mock) -> None:
        """Each known failure returns its documented status and error code."""
        get_route.return_value = Route(300.0, LINE)
        cases = [
            ({"start": "Westfield, KS"}, 400, "invalid_input"),
            ({"start": "Westfield KS", "finish": "Eastfield, OH"}, 400, "invalid_input"),
            ({"start": "Westfield, KS", "finish": "westfield, ks"}, 400, "invalid_input"),
            ({"start": "Atlantis, KS", "finish": "Eastfield, OH"}, 404, "place_not_found"),
        ]
        for data, status, code in cases:
            with self.subTest(data=data):
                body = self.post(data)
                self.assertEqual((body["status"], body["error"]["code"]), (status, code))

    def test_framework_errors_use_the_error_form(self, get_route: mock.Mock) -> None:
        """Broken JSON and a wrong method get the same error shape as every other error."""
        broken = self.client.post(URL, '{"start": ', content_type="application/json")
        self.assertEqual(broken.status_code, 400)
        self.assertEqual(broken.json()["error"]["code"], "invalid_input")
        wrong_method = self.client.put(URL, TRIP, format="json")
        self.assertEqual(wrong_method.status_code, 405)
        self.assertEqual(wrong_method.json()["error"]["code"], "method_not_allowed")
        get_route.assert_not_called()

    def test_routing_failures_map_to_errors(self, get_route: mock.Mock) -> None:
        """No road gives 422; a failing routing server gives 502 with a plain message."""
        for failure, status, code in [
            (NoRouteFound("no road"), 422, "no_route"),
            (RoutingError("HTTPSConnectionPool(host='internal')"), 502, "routing_unavailable"),
        ]:
            with self.subTest(code=code):
                cache.clear()
                get_route.side_effect = failure
                body = self.post()
                self.assertEqual((body["status"], body["error"]["code"]), (status, code))
                self.assertNotIn("internal", body["error"]["message"])

    def test_no_station_near_start_is_unplannable(self, get_route: mock.Mock) -> None:
        """With the first station 100 miles in, the empty tank cannot be filled."""
        get_route.return_value = Route(300.0, LINE)
        self.add_station(100, "3.000", 300)
        body = self.post()
        self.assertEqual((body["status"], body["error"]["code"]), (422, "no_fuel_plan"))

    def test_gap_over_max_range_is_unplannable(self, get_route: mock.Mock) -> None:
        """Stations 600 miles apart cannot be bridged on a 500-mile tank."""
        get_route.return_value = Route(1000.0, LINE)
        self.add_station(0, "3.000", 1000)
        self.add_station(600, "3.000", 1000)
        body = self.post()
        self.assertEqual((body["status"], body["error"]["code"]), (422, "no_fuel_plan"))


class ThinLineTests(SimpleTestCase):
    """Tests for shrinking the route line before it is sent."""

    def test_long_line_is_thinned_keeping_both_ends(self) -> None:
        """5,000 points become at most 2,000, with the first and last kept."""
        line = [(float(index), 0.0) for index in range(5000)]
        thinned = thin_line(line)
        self.assertLessEqual(len(thinned), 2000)
        self.assertEqual((thinned[0], thinned[-1]), (line[0], line[-1]))

    def test_short_line_is_unchanged(self) -> None:
        """A line already under the limit is returned as it is."""
        line = [(0.0, 0.0), (1.0, 1.0)]
        self.assertEqual(thin_line(line), line)
