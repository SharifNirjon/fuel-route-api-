"""Management command that loads US places and fuel stations from data/."""

import csv
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from routing.models import Place, Station
from routing.services.importing import (
    add_coordinates,
    clean_station_rows,
    merge_duplicate_stations,
    parse_places,
)

DATA_DIR = settings.BASE_DIR / "data"
UNMATCHED_SHOWN = 15


def read_rows(path: Path, delimiter: str) -> list[dict[str, str]]:
    """Read a delimited file into dicts, with whitespace stripped from the headers."""
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        reader.fieldnames = [name.strip() for name in reader.fieldnames]
        return list(reader)


class Command(BaseCommand):
    """Load places and stations, giving each station its city's coordinates."""

    help = "Load US places and fuel stations, and geocode stations by city."

    def add_arguments(self, parser) -> None:
        """Add options for the two input files."""
        parser.add_argument(
            "--stations", type=Path, default=DATA_DIR / "fuel-prices-for-be-assessment.csv"
        )
        parser.add_argument(
            "--places", type=Path, default=DATA_DIR / "2026_Gaz_place_national.txt"
        )

    def handle(self, *args, **options) -> None:
        """Read, clean, match and save, then print a summary."""
        station_rows = read_rows(options["stations"], ",")
        us_rows = clean_station_rows(station_rows)
        stations = merge_duplicate_stations(us_rows)
        places = parse_places(read_rows(options["places"], "|"))
        add_coordinates(stations, places)
        save(places, stations)
        self.report(len(station_rows), len(us_rows), stations)

    def report(self, rows_read: int, us_rows: int, stations: list[dict]) -> None:
        """Print import counts and the most common unmatched cities."""
        unmatched = Counter(
            (s["city"], s["state"]) for s in stations if s["latitude"] is None
        )
        unmatched_total = sum(unmatched.values())
        self.stdout.write(f"Rows read: {rows_read}")
        self.stdout.write(f"Canadian or invalid rows dropped: {rows_read - us_rows}")
        self.stdout.write(f"Distinct stations loaded: {len(stations)}")
        self.stdout.write(f"Stations matched: {len(stations) - unmatched_total}")
        self.stdout.write(f"Stations unmatched: {unmatched_total}")
        self.stdout.write(f"Top {UNMATCHED_SHOWN} unmatched city, state pairs:")
        for (city, state), count in unmatched.most_common(UNMATCHED_SHOWN):
            self.stdout.write(f"  {city}, {state}: {count}")


@transaction.atomic
def save(places: list[dict], stations: list[dict]) -> None:
    """Insert or update all places and stations in one transaction."""
    Place.objects.bulk_create(
        [Place(**place) for place in places],
        update_conflicts=True,
        unique_fields=["name_key", "state"],
        update_fields=["name", "latitude", "longitude"],
    )
    Station.objects.bulk_create(
        [Station(**station) for station in stations],
        update_conflicts=True,
        unique_fields=["opis_id"],
        update_fields=[
            "name", "address", "city", "state", "price_per_gallon", "latitude", "longitude",
        ],
    )
