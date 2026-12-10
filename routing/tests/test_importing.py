"""Tests for the station import functions and the load_stations command."""

import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from routing.models import Place, Station
from routing.services.importing import (
    add_coordinates,
    clean_station_rows,
    make_name_key,
    merge_duplicate_stations,
    parse_places,
    strip_place_type,
)

STATIONS_CSV = """OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price
1,Pilot #1,I-8 Exit 115,Gila Bend,AZ,10,3.899
1,Pilot Travel Center #1,I-8 Exit 115,Gila Bend,AZ,10,3.999
2,Petro Canada,Hwy 1,Calgary,AB,20,4.500
3,Nowhere Fuel,Main St,Nowhereville,TX,30,3.100
"""
PLACES_TXT = """USPS|NAME|INTPTLAT|INTPTLONG
AZ|Gila Bend town|32.947|-112.717
"""


def station_row(opis_id: str, price: str, state: str = "TX", name: str = "Stop") -> dict:
    """Return one raw CSV row with padded fields, as the real file has."""
    return {
        "OPIS Truckstop ID": opis_id, "Truckstop Name": f" {name} ", "Address": " I-40 ",
        "City": " Amarillo ", "State": f" {state} ", "Rack ID": "1", "Retail Price": price,
    }


class CleaningTests(SimpleTestCase):
    """Tests for the pure cleaning functions."""

    def test_canadian_rows_are_dropped(self) -> None:
        """Rows from Canadian provinces are removed and US rows are trimmed."""
        rows = clean_station_rows([station_row("1", "3.0"), station_row("2", "3.0", "ON")])
        self.assertEqual([row["State"] for row in rows], ["TX"])
        self.assertEqual(rows[0]["City"], "Amarillo")

    def test_two_prices_give_their_median(self) -> None:
        """Two rows for one ID become one station priced halfway between them."""
        rows = clean_station_rows(
            [station_row("7", "3.000", name="First"), station_row("7", "3.101", name="Second")]
        )
        [station] = merge_duplicate_stations(rows)
        self.assertEqual(station["price_per_gallon"], Decimal("3.051"))
        self.assertEqual(station["name"], "First")

    def test_three_prices_give_the_middle_one(self) -> None:
        """Three rows for one ID use the middle price, not the average."""
        rows = clean_station_rows(
            [station_row("7", "3.0"), station_row("7", "9.0"), station_row("7", "3.5")]
        )
        [station] = merge_duplicate_stations(rows)
        self.assertEqual(station["price_per_gallon"], Decimal("3.500"))

    def test_place_type_suffix_is_stripped(self) -> None:
        """"Gila Bend town" from the Census matches "Gila Bend" from the fuel CSV."""
        self.assertEqual(strip_place_type("Gila Bend town"), "Gila Bend")
        self.assertEqual(
            make_name_key(strip_place_type("Gila Bend town")), make_name_key("Gila Bend")
        )

    def test_capital_city_in_a_real_name_is_kept(self) -> None:
        """"Carson City" has no Census type word, so nothing is removed."""
        self.assertEqual(strip_place_type("Carson City"), "Carson City")

    def test_saint_abbreviation_gives_same_key(self) -> None:
        """"St. Louis" and "Saint Louis" share one key."""
        self.assertEqual(make_name_key("St. Louis"), make_name_key("Saint  Louis"))

    def test_unmatched_station_keeps_null_coordinates(self) -> None:
        """A station whose city has no place gets no coordinates."""
        places = parse_places(
            [{"USPS": "TX", "NAME": "Dallas city", "INTPTLAT": "1", "INTPTLONG": "2"}]
        )
        stations = merge_duplicate_stations(clean_station_rows([station_row("1", "3.0")]))
        add_coordinates(stations, places)
        self.assertIsNone(stations[0]["latitude"])
        self.assertIsNone(stations[0]["longitude"])

    def test_non_us_places_are_skipped(self) -> None:
        """Census rows outside the 50 states and DC (here Puerto Rico) are not loaded."""
        places = parse_places([
            {"USPS": "PR", "NAME": "Ponce", "INTPTLAT": "18.0", "INTPTLONG": "-66.6"},
            {"USPS": "TX", "NAME": "Dallas city", "INTPTLAT": "32.8", "INTPTLONG": "-96.8"},
        ])
        self.assertEqual([place["state"] for place in places], ["TX"])


class LoadStationsCommandTests(TestCase):
    """Tests for the load_stations management command."""

    def test_running_twice_gives_the_same_rows(self) -> None:
        """A second run updates rows in place instead of adding duplicates."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "stations.csv").write_text(STATIONS_CSV, encoding="utf-8")
        (folder / "places.txt").write_text(PLACES_TXT, encoding="utf-8")
        options = {"stations": folder / "stations.csv", "places": folder / "places.txt"}

        for _ in range(2):
            call_command("load_stations", stdout=StringIO(), **options)

        self.assertEqual(Place.objects.count(), 1)
        self.assertEqual(Station.objects.count(), 2)
        self.assertEqual(Station.objects.filter(latitude__isnull=False).count(), 1)
