from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from routing.services.fuel_optimizer import Candidate, plan_fuel_stops, InfeasibleRoute


def make_candidate(station_id, price, distance_along_route, city="Testville", state="TX"):
    return Candidate(
        station_id=station_id,
        name=f"Station {station_id}",
        city=city,
        state=state,
        price=price,
        lat=0.0,
        lon=0.0,
        distance_along_route=distance_along_route,
    )


class FuelOptimizerTests(TestCase):
    def test_no_stops_needed_within_range(self):
        stops, cost = plan_fuel_stops(
            candidates=[make_candidate(1, 3.00, 100)],
            total_distance_miles=400,
            max_range_miles=500,
            mpg=10,
        )
        self.assertEqual(stops, [])
        self.assertEqual(cost, 0)

    def test_single_stop_required(self):
        candidates = [
            make_candidate(1, 3.00, 100),
            make_candidate(2, 2.50, 450),  # cheapest, within first 500mi window
            make_candidate(3, 4.00, 900),
        ]
        stops, cost = plan_fuel_stops(
            candidates=candidates,
            total_distance_miles=950,
            max_range_miles=500,
            mpg=10,
        )
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0].station.station_id, 2)
        # remaining trip after stop 2: 950-450=500mi -> exactly fits full tank
        self.assertAlmostEqual(stops[0].gallons_purchased, 500 / 10, places=3)

    def test_prefers_cheaper_station_ahead_partial_fill(self):
        # Station A is the only one reachable from the full-tank start, so
        # the optimizer is forced to stop there. From A, station B (cheaper)
        # is reachable within a full tank's range, so it should buy just
        # enough at A to reach B, then fill up fully at the cheaper B.
        candidates = [
            make_candidate(1, 4.00, 400),   # A: within initial 500mi range
            make_candidate(2, 2.00, 750),   # B: cheaper, reachable from A (400+500=900>=750)
        ]
        stops, cost = plan_fuel_stops(
            candidates=candidates,
            total_distance_miles=1000,
            max_range_miles=500,
            mpg=10,
        )
        self.assertEqual(len(stops), 2)
        self.assertEqual(stops[0].station.station_id, 1)
        # tank on arrival at A: 500-400=100mi left; needs 750-400=350mi to reach B
        # -> buy 250mi worth = 25 gallons
        self.assertAlmostEqual(stops[0].gallons_purchased, 25.0, places=3)
        self.assertEqual(stops[1].station.station_id, 2)
        # arrives at B with empty tank, fills fully: 500mi worth = 50 gallons
        self.assertAlmostEqual(stops[1].gallons_purchased, 50.0, places=3)
        self.assertAlmostEqual(cost, 25.0 * 4.00 + 50.0 * 2.00, places=3)

    def test_infeasible_gap_raises(self):
        candidates = [make_candidate(1, 3.00, 600)]  # beyond first 500mi window
        with self.assertRaises(InfeasibleRoute):
            plan_fuel_stops(
                candidates=candidates,
                total_distance_miles=1000,
                max_range_miles=500,
                mpg=10,
            )


class RoutePlanAPITests(TestCase):
    """API-level test with the external geocoding/routing calls mocked out,
    so the test suite runs offline and fast."""

    @patch("routing.views.find_candidate_stations")
    @patch("routing.views.get_route")
    def test_route_endpoint_happy_path(self, mock_get_route, mock_find_candidates):
        mock_get_route.return_value = {
            "distance_miles": 300,
            "duration_seconds": 5 * 3600,
            "coords": [(41.8, -87.6), (39.1, -94.6)],
        }
        mock_find_candidates.return_value = []

        client = APIClient()
        response = client.post(
            "/api/route/",
            {"start": {"lat": 41.8, "lon": -87.6}, "finish": {"lat": 39.1, "lon": -94.6}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["distance_miles"], 300)
        self.assertEqual(response.data["fuel_stops"], [])
        self.assertEqual(response.data["total_fuel_cost"], 0)
