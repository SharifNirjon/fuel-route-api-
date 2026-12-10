"""Tests for the OSRM routing client; the HTTP session is always mocked, never real."""

from unittest import mock

import requests
from django.conf import settings
from django.test import SimpleTestCase

from routing.models import Place
from routing.services.routing_client import NoRouteFound, RoutingError, get_route

CHICAGO = Place(name="Chicago", name_key="chicago", state="IL", latitude=41.88, longitude=-87.63)
DENVER = Place(name="Denver", name_key="denver", state="CO", latitude=39.74, longitude=-104.99)
OK_BODY = {
    "code": "Ok",
    "routes": [
        {
            "distance": 160934.4,  # Exactly 100 miles in metres.
            "geometry": {"type": "LineString", "coordinates": [[-87.63, 41.88], [-104.99, 39.74]]},
        }
    ],
}


def fake_response(status: int, body: object) -> mock.Mock:
    """Return a stand-in for requests.Response with a status and a JSON body."""
    return mock.Mock(status_code=status, json=mock.Mock(return_value=body))


@mock.patch("routing.services.routing_client.SESSION.get")
class GetRouteTests(SimpleTestCase):
    """Tests for get_route with every network call faked."""

    def test_success_is_parsed(self, get: mock.Mock) -> None:
        """A normal OSRM answer gives miles and (longitude, latitude) points."""
        get.return_value = fake_response(200, OK_BODY)
        route = get_route(CHICAGO, DENVER)
        self.assertAlmostEqual(route.distance_miles, 100)
        self.assertEqual(route.coordinates, [(-87.63, 41.88), (-104.99, 39.74)])

    def test_request_is_sent_once_with_longitude_first(self, get: mock.Mock) -> None:
        """One GET, longitude before latitude, with the timeout and User-Agent."""
        get.return_value = fake_response(200, OK_BODY)
        get_route(CHICAGO, DENVER)
        get.assert_called_once()
        url = get.call_args.args[0]
        self.assertTrue(url.endswith("/route/v1/driving/-87.63,41.88;-104.99,39.74"))
        self.assertEqual(get.call_args.kwargs["timeout"], settings.OSRM_TIMEOUT_SECONDS)
        self.assertEqual(
            get.call_args.kwargs["headers"], {"User-Agent": settings.ROUTING_USER_AGENT}
        )
        self.assertEqual(
            get.call_args.kwargs["params"], {"overview": "full", "geometries": "geojson"}
        )

    def test_network_failures_raise_routing_error(self, get: mock.Mock) -> None:
        """A timeout or a lost connection becomes RoutingError, keeping the cause."""
        for failure in [requests.Timeout("slow"), requests.ConnectionError("down")]:
            with self.subTest(failure=failure):
                get.side_effect = failure
                with self.assertRaises(RoutingError) as caught:
                    get_route(CHICAGO, DENVER)
                self.assertIs(caught.exception.__cause__, failure)

    def test_error_statuses_raise_routing_error(self, get: mock.Mock) -> None:
        """HTTP 500 and 429 (rate limited) become RoutingError."""
        for status in [500, 429]:
            with self.subTest(status=status):
                get.return_value = fake_response(status, {"message": "error"})
                with self.assertRaisesMessage(RoutingError, f"HTTP {status}"):
                    get_route(CHICAGO, DENVER)

    def test_invalid_json_raises_routing_error(self, get: mock.Mock) -> None:
        """A body that is not JSON becomes RoutingError."""
        response = fake_response(200, None)
        response.json.side_effect = requests.JSONDecodeError("Expecting value", "<html>", 0)
        get.return_value = response
        with self.assertRaisesMessage(RoutingError, "invalid JSON"):
            get_route(CHICAGO, DENVER)

    def test_no_route_raises_no_route_found(self, get: mock.Mock) -> None:
        """OSRM's NoRoute answer, sent with HTTP 400, becomes NoRouteFound."""
        get.return_value = fake_response(400, {"code": "NoRoute", "message": "Impossible route"})
        with self.assertRaises(NoRouteFound):
            get_route(CHICAGO, DENVER)

    def test_unusable_answers_raise_routing_error(self, get: mock.Mock) -> None:
        """No routes, a one-point line, or a missing field all become RoutingError."""
        one_point = {"distance": 1, "geometry": {"coordinates": [[-87.63, 41.88]]}}
        for body in [
            {"code": "Ok", "routes": []},
            {"code": "Ok", "routes": [one_point]},
            {"code": "Ok"},
            [],
        ]:
            with self.subTest(body=body):
                get.return_value = fake_response(200, body)
                with self.assertRaises(RoutingError):
                    get_route(CHICAGO, DENVER)
