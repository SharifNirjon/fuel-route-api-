"""Tests for the trip map page, which only reads plans the API already cached."""

from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase

from routing.models import Place, Station
from routing.services.routing_client import Route
from routing.services.stations import clear_cache
from routing.tests.test_api import LINE, TRIP, WEST_LON

TRIP_ID = "abc123"
XSS_NAME = "<script>alert(1)</script>"


def cached_plan(station_name: str = "Pilot Travel Center") -> dict:
    """Return a small plan in the same shape the API stores in the cache."""
    return {
        "distance_miles": 300.0,
        "total_gallons": "30.00",
        "total_fuel_cost_usd": "103.77",
        "fuel_stops": [{
            "name": station_name, "address": "I-70", "city": "Westfield", "state": "KS",
            "lat": 40.0, "lon": -100.0, "mile_marker": 0.0,
            "price_per_gallon": "3.459", "gallons": "30.00", "cost_usd": "103.77",
        }],
        "route_geojson": {"type": "LineString", "coordinates": [[-100.0, 40.0], [-95.0, 40.0]]},
    }


@mock.patch("routing.services.trip_planner.get_route")
class TripMapTests(TestCase):
    """The map page shows cached trips and never plans one itself."""

    def setUp(self) -> None:
        """Start every test with an empty cache."""
        cache.clear()

    def test_cached_trip_renders_map(self, get_route: mock.Mock) -> None:
        """A cached trip gives the map page with its data element and OSM attribution."""
        cache.set(TRIP_ID, cached_plan())
        response = self.client.get(f"/map/{TRIP_ID}/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "routing/map.html")
        self.assertContains(response, '<script id="trip-data" type="application/json">')
        self.assertContains(response, "OpenStreetMap contributors")
        get_route.assert_not_called()

    def test_page_shows_totals_and_station(self, get_route: mock.Mock) -> None:
        """The summary shows the totals and the stop's station name."""
        cache.set(TRIP_ID, cached_plan())
        response = self.client.get(f"/map/{TRIP_ID}/")
        for text in ("300.0 miles", "30.00 gallons", "$103.77", "Pilot Travel Center"):
            self.assertContains(response, text)
        get_route.assert_not_called()

    def test_unknown_trip_is_404(self, get_route: mock.Mock) -> None:
        """A trip that is not cached gives 404 and asks for a new API request."""
        response = self.client.get("/map/neverplanned/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "routing/map_expired.html")
        self.assertContains(response, "no longer saved", status_code=404)
        get_route.assert_not_called()

    def test_station_name_is_escaped(self, get_route: mock.Mock) -> None:
        """A script tag in a station name never reaches the page as a real tag."""
        cache.set(TRIP_ID, cached_plan(XSS_NAME))
        response = self.client.get(f"/map/{TRIP_ID}/")
        self.assertNotContains(response, XSS_NAME)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        get_route.assert_not_called()


@mock.patch("routing.services.trip_planner.get_route")
class ApiToMapTests(TestCase):
    """The map_url from the API opens the map without a second routing call."""

    def setUp(self) -> None:
        """Create the trip's cities and one station, with empty caches."""
        cache.clear()
        clear_cache()
        self.addCleanup(clear_cache)
        Place.objects.create(
            name="Westfield", name_key="westfield", state="KS", latitude=40.0, longitude=WEST_LON
        )
        Place.objects.create(
            name="Eastfield", name_key="eastfield", state="OH", latitude=40.0, longitude=-80.0
        )
        Station.objects.create(
            opis_id=1, name="Start Fuel", address="I-70", city="Westfield", state="KS",
            price_per_gallon=Decimal("3.459"), latitude=40.0, longitude=WEST_LON,
        )

    def test_map_url_from_api_opens_map(self, get_route: mock.Mock) -> None:
        """POST a trip, then GET its map_url: 200 and one routing call in total."""
        get_route.return_value = Route(300.0, LINE)
        api_response = self.client.post("/api/v1/route/", TRIP, content_type="application/json")
        response = self.client.get(api_response.json()["map_url"])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Start Fuel")
        self.assertEqual(get_route.call_count, 1)
