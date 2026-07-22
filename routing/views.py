import logging

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from django.views.generic import TemplateView
from .serializers import RouteRequestSerializer
from .services.routing_client import geocode_location, get_route, LocationNotFound, RoutingError
from .services.station_matcher import find_candidate_stations
from .services.fuel_optimizer import plan_fuel_stops, InfeasibleRoute

logger = logging.getLogger(__name__)


def _resolve_location(loc):
    """loc: {"text":..., "lat":..., "lon":...} -> (lat, lon)"""
    if loc["lat"] is not None:
        return (loc["lat"], loc["lon"])
    return geocode_location(loc["text"])


class RoutePlanView(APIView):
    """
    POST /api/route/
    Body: {"start": "Chicago, IL", "finish": "Dallas, TX"}
          (or {"start": {"lat": 41.8, "lon": -87.6}, "finish": {...}})

    Returns the driving route plus a cost-optimal set of fuel stops.
    """

    def post(self, request):
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            start_coords = _resolve_location(data["start"])
            finish_coords = _resolve_location(data["finish"])
        except LocationNotFound as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            route = get_route(start_coords, finish_coords)
        except RoutingError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        candidates = find_candidate_stations(route["coords"])

        try:
            stops, total_cost = plan_fuel_stops(
                candidates=candidates,
                total_distance_miles=route["distance_miles"],
                max_range_miles=settings.VEHICLE_MAX_RANGE_MILES,
                mpg=settings.VEHICLE_MPG,
            )
        except InfeasibleRoute as exc:
            return Response(
                {
                    "error": str(exc),
                    "hint": "No fuel station data covers a segment of this route within "
                            "the vehicle's max range.",
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        total_gallons = sum(s.gallons_purchased for s in stops)

        response = {
            "start": {"lat": start_coords[0], "lon": start_coords[1]},
            "finish": {"lat": finish_coords[0], "lon": finish_coords[1]},
            "distance_miles": round(route["distance_miles"], 1),
            "duration_hours": round(route["duration_seconds"] / 3600, 2),
            "vehicle": {
                "max_range_miles": settings.VEHICLE_MAX_RANGE_MILES,
                "mpg": settings.VEHICLE_MPG,
            },
            "route_geometry": [{"lat": lat, "lon": lon} for lat, lon in route["coords"]],
            "fuel_stops": [
                {
                    "station_id": s.station.station_id,
                    "name": s.station.name,
                    "city": s.station.city,
                    "state": s.station.state,
                    "location": {"lat": s.station.lat, "lon": s.station.lon},
                    "price_per_gallon": round(s.station.price, 3),
                    "distance_along_route_miles": round(s.station.distance_along_route, 1),
                    "gallons_purchased": round(s.gallons_purchased, 2),
                    "cost": round(s.cost, 2),
                }
                for s in stops
            ],
            "total_fuel_cost": round(total_cost, 2),
            "total_gallons_purchased": round(total_gallons, 2),
            "assumptions": [
                "Vehicle departs the origin with a full tank, so no stop is needed "
                "for the first leg (up to max_range_miles).",
                "total_fuel_cost only reflects fuel purchased at stops along the route.",
                "Fuel stations are matched to the route within a "
                f"{settings.ROUTE_CORRIDOR_BUFFER_MILES}-mile corridor buffer.",
            ],
        }
        return Response(response, status=status.HTTP_200_OK)
class IndexView(TemplateView):
    template_name = "routing/index.html"