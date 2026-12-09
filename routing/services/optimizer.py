"""Greedy fuel planner: where to buy fuel along a route, and how much."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MAX_RANGE_MILES = 500
MILES_PER_GALLON = 10
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Station:
    """A fuel station at a distance along the route, with an optional database id."""

    mile: float
    price: Decimal
    id: int | None = None


@dataclass(frozen=True)
class Purchase:
    """Fuel bought at one station, with its cost rounded to whole cents."""

    station: Station
    gallons: Decimal
    cost: Decimal


@dataclass(frozen=True)
class FuelPlan:
    """All purchases for a trip, with the trip's total gallons and cost."""

    purchases: list[Purchase]
    total_gallons: Decimal
    total_cost: Decimal


class InfeasibleRoute(Exception):
    """Raised when the vehicle cannot complete the route on the given stations."""


def to_decimal(miles: float) -> Decimal:
    """Convert miles to Decimal through str(), so 0.1 stays exactly 0.1."""
    return Decimal(str(miles))


def plan_fuel(
    total_miles: float,
    stations: list[Station],
    max_range: int = MAX_RANGE_MILES,
    mpg: int = MILES_PER_GALLON,
) -> FuelPlan:
    """Return the cheapest fuel plan for the route, starting with an empty tank."""
    # Why greedy is optimal: fuel bought here only needs to cover the miles
    # until fuel gets cheaper. If a cheaper station is in reach, buy just enough
    # to get there. If none is, this is the cheapest fuel for a full tank's
    # distance, so fill up (or buy just enough to finish).
    stations = [station for station in stations if station.mile <= total_miles]
    if not stations or stations[0].mile != 0:
        raise InfeasibleRoute("no station at mile 0 to buy the first fuel")

    purchases = []
    tank = Decimal(0)  # Fuel in the tank, measured in miles it can drive.
    index: int | None = 0
    while index is not None:
        here = stations[index]
        next_index, fuel_needed = choose_next(stations, index, total_miles, max_range)
        if fuel_needed > tank:
            purchases.append(buy(here, (fuel_needed - tank) / mpg))
            tank = fuel_needed
        next_mile = total_miles if next_index is None else stations[next_index].mile
        tank -= to_decimal(next_mile) - to_decimal(here.mile)
        index = next_index

    total_cost = sum((purchase.cost for purchase in purchases), Decimal(0))
    return FuelPlan(purchases, to_decimal(total_miles) / mpg, total_cost)


def choose_next(
    stations: list[Station], index: int, total_miles: float, max_range: int
) -> tuple[int | None, Decimal]:
    """Pick the next stop (None for the destination) and the fuel, in miles, to leave with."""
    here = stations[index]
    start = to_decimal(here.mile)
    reachable = []
    for later in range(index + 1, len(stations)):
        distance = to_decimal(stations[later].mile) - start
        # Stations are sorted, so the first one out of range ends the search.
        if distance > max_range:
            break
        if stations[later].price < here.price:
            return later, distance
        reachable.append(later)
    if to_decimal(total_miles) - start <= max_range:
        return None, to_decimal(total_miles) - start
    if not reachable:
        raise InfeasibleRoute(
            f"no station within {max_range} miles after mile {here.mile:g}"
        )
    cheapest = min(reachable, key=lambda later: (stations[later].price, -stations[later].mile))
    return cheapest, Decimal(max_range)


def buy(station: Station, gallons: Decimal) -> Purchase:
    """Buy gallons at a station, rounding the cost to whole cents."""
    cost = (gallons * station.price).quantize(CENT, rounding=ROUND_HALF_UP)
    return Purchase(station, gallons, cost)
