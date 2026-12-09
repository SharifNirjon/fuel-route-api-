"""Tests for the greedy fuel planner, cross-checked against dynamic programming."""

import random
from decimal import Decimal

from django.test import SimpleTestCase

from routing.services.optimizer import FuelPlan, InfeasibleRoute, Station, plan_fuel

RANDOM_CASES = 300
RANDOM_SEED = 2026


def stations(*pairs: tuple[float, str]) -> list[Station]:
    """Build stations from (mile, price) pairs, with prices given as strings."""
    return [Station(mile, Decimal(price)) for mile, price in pairs]


def summary(plan: FuelPlan) -> list[tuple[float, Decimal]]:
    """Return (mile, gallons) for every purchase in a plan."""
    return [(purchase.station.mile, purchase.gallons) for purchase in plan.purchases]


def cheapest_cost_cents(total: int, route: list[tuple[int, int]], max_range: int) -> int | None:
    """Try every fuel level at every station (mpg = 1); return the lowest cost, or None."""
    arrivals = {0: 0}  # Fuel on arrival at the current station -> lowest cost so far.
    for position, (mile, price) in enumerate(route):
        departures: dict[int, int] = {}
        for fuel, cost in arrivals.items():
            for leave_with in range(fuel, max_range + 1):
                new_cost = cost + (leave_with - fuel) * price
                departures[leave_with] = min(new_cost, departures.get(leave_with, new_cost))
        next_mile = route[position + 1][0] if position + 1 < len(route) else total
        gap = next_mile - mile
        arrivals = {fuel - gap: cost for fuel, cost in departures.items() if fuel >= gap}
    return min(arrivals.values()) if arrivals else None


class PlanFuelTests(SimpleTestCase):
    """Hand-made cases for plan_fuel."""

    def test_worked_example(self) -> None:
        """Skips the dear station at mile 600 and waits for the cheap one at 750."""
        plan = plan_fuel(
            1200, stations((0, "3.50"), (300, "3.20"), (600, "3.60"), (750, "3.00"))
        )
        self.assertEqual(summary(plan), [(0, 30), (300, 45), (750, 45)])
        self.assertEqual(plan.total_cost, Decimal("384.00"))
        self.assertEqual(plan.total_gallons, 120)

    def test_short_trip_buys_exactly_what_it_needs(self) -> None:
        """A 420-mile trip buys 42 gallons at the start, with cost rounded to cents."""
        plan = plan_fuel(420, stations((0, "3.459")))
        self.assertEqual(summary(plan), [(0, Decimal("42"))])
        self.assertEqual(plan.total_cost, Decimal("145.28"))

    def test_gap_of_exactly_max_range_is_feasible(self) -> None:
        """A 500-mile gap is just reachable on a full tank."""
        plan = plan_fuel(1000, stations((0, "3.00"), (500, "3.00")))
        self.assertEqual(plan.total_gallons, 100)

    def test_gap_beyond_max_range_is_infeasible(self) -> None:
        """A 500.01-mile gap cannot be crossed."""
        with self.assertRaisesMessage(InfeasibleRoute, "after mile 0"):
            plan_fuel(1000.01, stations((0, "3.00"), (500.01, "3.00")))

    def test_no_station_at_start_is_infeasible(self) -> None:
        """The empty tank must be filled at mile 0."""
        with self.assertRaises(InfeasibleRoute):
            plan_fuel(100, stations((10, "3.00")))

    def test_last_station_too_far_from_destination_is_infeasible(self) -> None:
        """The error names the last station the vehicle could reach."""
        message = "no station within 500 miles after mile 100"
        with self.assertRaisesMessage(InfeasibleRoute, message):
            plan_fuel(700, stations((0, "3.00"), (100, "3.00")))

    def test_equal_prices_fill_up_and_go_farthest(self) -> None:
        """With every price equal, fill up and jump to the farthest station in reach."""
        plan = plan_fuel(600, stations((0, "3.00"), (100, "3.00"), (200, "3.00")))
        self.assertEqual(summary(plan), [(0, 50), (200, 10)])
        self.assertEqual(plan.total_cost, Decimal("180.00"))


class CrossCheckTests(SimpleTestCase):
    """Compare the greedy plan with the dynamic-programming optimum on random routes."""

    def test_greedy_matches_dynamic_programming(self) -> None:
        """Greedy cost equals the optimum, and impossible routes raise InfeasibleRoute."""
        rng = random.Random(RANDOM_SEED)
        outcomes = {"feasible": 0, "infeasible": 0}
        for _ in range(RANDOM_CASES):
            max_range = rng.randint(5, 20)
            total = rng.randint(1, 60)
            miles = sorted({0} | {rng.randint(1, total) for _ in range(rng.randint(0, 8))})
            route = [(mile, rng.randint(100, 500)) for mile in miles]
            expected = cheapest_cost_cents(total, route, max_range)
            plan_stations = [Station(mile, Decimal(cents) / 100) for mile, cents in route]
            with self.subTest(total=total, route=route, max_range=max_range):
                if expected is None:
                    outcomes["infeasible"] += 1
                    with self.assertRaises(InfeasibleRoute):
                        plan_fuel(total, plan_stations, max_range=max_range, mpg=1)
                else:
                    outcomes["feasible"] += 1
                    plan = plan_fuel(total, plan_stations, max_range=max_range, mpg=1)
                    self.assertEqual(plan.total_cost, Decimal(expected) / 100)
        # Guard against a generator that only ever produces one kind of case.
        self.assertGreater(outcomes["feasible"], 50)
        self.assertGreater(outcomes["infeasible"], 50)
