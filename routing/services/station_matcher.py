"""
Finds which fuel stations sit "on" a given route (within a corridor buffer)
and tags each one with how far along the route it is, in miles. This runs
entirely in-process against the DB -- no external API calls.
"""
import numpy as np
from django.conf import settings

from routing.models import FuelStation
from routing.services.fuel_optimizer import Candidate
from routing.services.geo_utils import cumulative_distances_miles, haversine_miles

MAX_ROUTE_SAMPLE_POINTS = 800  # cap for performance; route is resampled evenly


def _resample_route(coords, cum_dist):
    """Thin out a dense OSRM polyline to at most MAX_ROUTE_SAMPLE_POINTS
    points, evenly spaced by distance, so the nearest-neighbor search below
    stays fast regardless of how detailed the raw geometry is."""
    if len(coords) <= MAX_ROUTE_SAMPLE_POINTS:
        return np.array(coords), cum_dist
    idx = np.linspace(0, len(coords) - 1, MAX_ROUTE_SAMPLE_POINTS).astype(int)
    idx = np.unique(idx)
    return np.array(coords)[idx], cum_dist[idx]


def find_candidate_stations(route_coords, corridor_buffer_miles=None):
    """
    route_coords: list of (lat, lon) tuples describing the route, in order.
    Returns a list of fuel_optimizer.Candidate, each tagged with
    distance_along_route (miles from the start of the route).
    """
    buffer_miles = corridor_buffer_miles or settings.ROUTE_CORRIDOR_BUFFER_MILES

    cum_dist = cumulative_distances_miles(route_coords)
    sample_coords, sample_cum = _resample_route(route_coords, cum_dist)

    lats = sample_coords[:, 0]
    lons = sample_coords[:, 1]

    # Rough bounding box pre-filter (degrees) to cut down the candidate set
    # before doing precise haversine distance checks.
    pad_deg = buffer_miles / 55.0  # ~55 miles per degree of lat, conservative
    min_lat, max_lat = lats.min() - pad_deg, lats.max() + pad_deg
    min_lon, max_lon = lons.min() - pad_deg, lons.max() + pad_deg

    qs = FuelStation.objects.filter(
        latitude__gte=min_lat, latitude__lte=max_lat,
        longitude__gte=min_lon, longitude__lte=max_lon,
        latitude__isnull=False, longitude__isnull=False,
    ).values("id", "name", "city", "state", "retail_price", "latitude", "longitude")

    stations = list(qs)
    if not stations:
        return []

    station_lats = np.array([s["latitude"] for s in stations])
    station_lons = np.array([s["longitude"] for s in stations])

    # For each station, find the nearest sampled route point (vectorized).
    # shape: (n_stations, n_samples)
    dists = haversine_miles(
        station_lats[:, None], station_lons[:, None],
        lats[None, :], lons[None, :],
    )
    nearest_idx = np.argmin(dists, axis=1)
    nearest_dist = dists[np.arange(len(stations)), nearest_idx]

    candidates = []
    for i, station in enumerate(stations):
        if nearest_dist[i] <= buffer_miles:
            candidates.append(
                Candidate(
                    station_id=station["id"],
                    name=station["name"],
                    city=station["city"],
                    state=station["state"],
                    price=float(station["retail_price"]),
                    lat=station["latitude"],
                    lon=station["longitude"],
                    distance_along_route=float(sample_cum[nearest_idx[i]]),
                )
            )

    return candidates
