"""Pure functions that clean the fuel price CSV and the Census place list."""

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

US_STATES = frozenset(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS "
    "MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
# Case matters: the Census writes types in lowercase (or "CDP"), so the capital
# "City" in a real name like "Carson City" is kept.
PLACE_TYPES = frozenset(["city", "town", "village", "CDP", "borough", "municipality"])
PRICE_STEP = Decimal("0.001")


def make_name_key(name: str) -> str:
    """Return the lowercase matching key for a city name."""
    key = name.lower()
    # Expand before removing periods, so "St. Louis" and "Saint Louis" agree.
    key = re.sub(r"\bst\.", "saint ", key)
    key = re.sub(r"\bft\.", "fort ", key)
    return " ".join(key.replace(".", "").split())


def strip_place_type(name: str) -> str:
    """Remove a trailing Census place type, e.g. "Gila Bend town" -> "Gila Bend"."""
    base, _, last_word = name.rpartition(" ")
    if base and last_word in PLACE_TYPES:
        return base
    return name


def clean_station_rows(rows: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    """Trim every field, uppercase the state, and keep only US rows."""
    cleaned = []
    for row in rows:
        row = {key: value.strip() for key, value in row.items()}
        row["State"] = row["State"].upper()
        if row["State"] in US_STATES:
            cleaned.append(row)
    return cleaned


def merge_duplicate_stations(rows: Iterable[dict[str, str]]) -> list[dict]:
    """Collapse rows sharing an OPIS ID into one station priced at their median."""
    groups: dict[int, list[dict[str, str]]] = {}
    for row in rows:
        groups.setdefault(int(row["OPIS Truckstop ID"]), []).append(row)
    return [build_station(opis_id, group) for opis_id, group in groups.items()]


def build_station(opis_id: int, rows: list[dict[str, str]]) -> dict:
    """Build station fields from all rows of one OPIS ID, using the first for text."""
    first = rows[0]
    price = median(Decimal(row["Retail Price"]) for row in rows)
    return {
        "opis_id": opis_id,
        "name": first["Truckstop Name"],
        "address": first["Address"],
        "city": first["City"],
        "state": first["State"],
        "price_per_gallon": price.quantize(PRICE_STEP, rounding=ROUND_HALF_UP),
    }


def parse_places(rows: Iterable[dict[str, str]]) -> list[dict]:
    """Build one US place per (name_key, state), keeping the first duplicate."""
    places: dict[tuple[str, str], dict] = {}
    for row in rows:
        state = row["USPS"].strip().upper()
        name = strip_place_type(row["NAME"].strip())
        key = (make_name_key(name), state)
        if state in US_STATES and key not in places:
            places[key] = {
                "name": name,
                "name_key": key[0],
                "state": state,
                "latitude": float(row["INTPTLAT"]),
                "longitude": float(row["INTPTLONG"]),
            }
    return list(places.values())


def add_coordinates(stations: list[dict], places: list[dict]) -> None:
    """Copy coordinates onto each station from its matching place, or None."""
    lookup = {(place["name_key"], place["state"]): place for place in places}
    for station in stations:
        place = lookup.get((make_name_key(station["city"]), station["state"]))
        station["latitude"] = place["latitude"] if place else None
        station["longitude"] = place["longitude"] if place else None
