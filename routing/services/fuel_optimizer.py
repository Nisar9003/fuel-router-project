"""
Core algorithm: given a route and a set of candidate fuel stations
(each tagged with how far along the route they sit), pick a cost-minimal
set of fuel stops that respects the vehicle's max range, and compute the
total fuel spend for the trip.

ASSUMPTIONS (documented -- call these out in the Loom):
  1. The vehicle departs the origin with a full tank (VEHICLE_MAX_RANGE_MILES
     of range), so the very first leg of up to 500 miles never requires a
     stop. This mirrors how a real driver would start a trip.
  2. The vehicle can fill up to a *partial* amount (not just "full tank"),
     which lets the optimizer buy just enough fuel to reach a cheaper
     station up ahead instead of always topping off at a pricier one.
  3. Total cost only counts fuel actually purchased along the route (the
     starting full tank is treated as already paid for / not part of this
     trip's cost), so total_gallons_purchased is generally a bit less than
     trip_distance / mpg. This is called out explicitly in the API response.

ALGORITHM (greedy, O(n log n)):
  Repeat until the destination is within current range:
    - Among stations reachable within current range, drive to the CHEAPEST
      one (that's always a valid, useful stop).
    - At that stop, look ahead up to a full tank's range for a cheaper
      station. If one exists, buy just enough fuel to reach it. If not,
      fill the tank all the way (this is the cheapest fuel available
      before we lose the ability to reach anything past it).
  This is the standard optimal-substructure greedy for the classic
  "minimum fuel cost with bounded tank capacity" problem.
"""
from dataclasses import dataclass, field
from typing import List, Optional


class InfeasibleRoute(Exception):
    """Raised when two consecutive reachable stations (or start/finish and
    the nearest station) are farther apart than the vehicle's max range."""


@dataclass
class Candidate:
    station_id: int
    name: str
    city: str
    state: str
    price: float
    lat: float
    lon: float
    distance_along_route: float  # miles from trip origin


@dataclass
class FuelStop:
    station: Candidate
    gallons_purchased: float
    cost: float


def plan_fuel_stops(
    candidates: List[Candidate],
    total_distance_miles: float,
    max_range_miles: float,
    mpg: float,
) -> "tuple[List[FuelStop], float]":
    """
    Returns (stops, total_cost).
    Raises InfeasibleRoute if the trip can't be completed within the
    given max_range_miles using only the supplied candidate stations.
    """
    stations = sorted(candidates, key=lambda c: c.distance_along_route)

    pos = 0.0
    tank_miles = max_range_miles  # starts full, see module docstring
    stops: List[FuelStop] = []
    total_cost = 0.0

    while pos + tank_miles < total_distance_miles - 1e-6:
        reach_limit = pos + tank_miles
        reachable = [s for s in stations if pos < s.distance_along_route <= reach_limit]

        if not reachable:
            raise InfeasibleRoute(
                f"No fuel station within {max_range_miles} miles of mile "
                f"{pos:.1f} (needed before mile {reach_limit:.1f}). "
                "Trip is not completable with the available station data."
            )

        # Drive to the cheapest reachable station.
        cheapest = min(reachable, key=lambda s: (s.price, s.distance_along_route))
        tank_miles -= (cheapest.distance_along_route - pos)
        pos = cheapest.distance_along_route

        # Look ahead a full tank's range for something cheaper.
        window_limit = pos + max_range_miles
        cheaper_ahead = [
            s for s in stations
            if pos < s.distance_along_route <= window_limit and s.price < cheapest.price
        ]

        if cheaper_ahead:
            target = min(cheaper_ahead, key=lambda s: s.distance_along_route)
            needed_miles = target.distance_along_route - pos
            fill_miles = max(0.0, needed_miles - tank_miles)
            fill_miles = min(fill_miles, max_range_miles - tank_miles)
        else:
            fill_miles = max_range_miles - tank_miles

        if fill_miles > 1e-6:
            gallons = fill_miles / mpg
            cost = gallons * cheapest.price
            total_cost += cost
            tank_miles += fill_miles
            stops.append(FuelStop(station=cheapest, gallons_purchased=gallons, cost=cost))

    return stops, total_cost
