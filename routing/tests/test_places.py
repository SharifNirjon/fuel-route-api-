"""Tests for looking up places from "City, ST" text."""

from django.test import TestCase

from routing.models import Place
from routing.services.places import InvalidLocation, PlaceNotFound, find_place


class FindPlaceTests(TestCase):
    """Tests for find_place and the text it accepts."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create the places the lookups should find."""
        cls.new_york = Place.objects.create(
            name="New York", name_key="new york", state="NY", latitude=40.7, longitude=-74.0
        )
        cls.st_louis = Place.objects.create(
            name="St. Louis", name_key="saint louis", state="MO", latitude=38.6, longitude=-90.2
        )

    def test_well_formed_text_resolves(self) -> None:
        """Normal, untidy and abbreviated spellings all find their place."""
        cases = {
            "New York, NY": self.new_york,
            "  new york ,ny": self.new_york,
            "St. Louis, MO": self.st_louis,
            "saint louis,mo": self.st_louis,
        }
        for text, place in cases.items():
            with self.subTest(text=text):
                self.assertEqual(find_place(text), place)

    def test_malformed_text_is_invalid(self) -> None:
        """Text without a comma, with a 3-letter state, or empty is rejected."""
        for text in ["New York NY", "New York, NYC", "", "   ", ", NY"]:
            with self.subTest(text=text):
                with self.assertRaisesMessage(InvalidLocation, '"City, ST"'):
                    find_place(text)

    def test_unknown_city_is_not_found(self) -> None:
        """A well-formed city that was never imported is reported as not found."""
        with self.assertRaises(PlaceNotFound):
            find_place("Atlantis, NY")

    def test_non_us_place_is_not_found(self) -> None:
        """A Canadian city has the right form but only US places are imported."""
        with self.assertRaises(PlaceNotFound):
            find_place("Toronto, ON")
