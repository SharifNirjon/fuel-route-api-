"""Tests for the Place and Station model constraints."""

from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from routing.models import Place, Station


def make_station(opis_id: int, price: Decimal = Decimal("3.459")) -> Station:
    """Create and save a station with placeholder details."""
    return Station.objects.create(
        opis_id=opis_id,
        name="Test Truckstop",
        address="I-40, EXIT 1",
        city="Amarillo",
        state="TX",
        price_per_gallon=price,
    )


class PlaceModelTests(TestCase):
    """Tests for Place."""

    def test_duplicate_name_key_and_state_is_rejected(self) -> None:
        """Two places with the same name_key and state cannot both exist."""
        Place.objects.create(
            name="Springfield", name_key="springfield", state="IL",
            latitude=39.78, longitude=-89.65,
        )
        # atomic() keeps the failed insert from breaking the test's transaction.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Place.objects.create(
                name="Springfield", name_key="springfield", state="IL",
                latitude=0.0, longitude=0.0,
            )


class StationModelTests(TestCase):
    """Tests for Station."""

    def test_duplicate_opis_id_is_rejected(self) -> None:
        """Two stations cannot share an OPIS ID."""
        make_station(opis_id=7)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_station(opis_id=7)

    def test_station_saves_with_null_coordinates(self) -> None:
        """A station can be stored before it has been geocoded."""
        station = make_station(opis_id=8)
        station.refresh_from_db()
        self.assertIsNone(station.latitude)
        self.assertIsNone(station.longitude)

    def test_price_is_stored_as_exact_decimal(self) -> None:
        """The price comes back from the database as the exact Decimal saved."""
        station = make_station(opis_id=9, price=Decimal("3.459"))
        station.refresh_from_db()
        self.assertIsInstance(station.price_per_gallon, Decimal)
        self.assertEqual(station.price_per_gallon, Decimal("3.459"))
