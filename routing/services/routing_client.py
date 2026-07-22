"""
Thin client around:
  1) Photon (komoot, OSM-based) - turns a free-text "start"/"finish" location
     into coordinates. Only called when the caller didn't already pass
     lat/lon. We use Photon rather than nominatim.openstreetmap.org because
     Nominatim's public instance blocks most scripted/non-browser clients
     with a 403 (Cloudflare bot protection), regardless of headers.
  2) OSRM public demo server - a single call returns the driving route
     geometry + total distance for the whole trip. This is the ONE
     "map/routing API" call per request that the assessment asks us to
     minimize (the Photon geocoding calls are a separate, free service
     and only run if the request used place names instead of coordinates).
"""
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

PHOTON_URL = "https://photon.komoot.io/api/"
HEADERS = {"User-Agent": "fuel-route-assessment/1.0 (contact: example@example.com)"}


class LocationNotFound(Exception):
    pass


class RoutingError(Exception):
    pass


def geocode_location(text: str):
    """Resolve a free-text place name/address to (lat, lon)."""
    params = {"q": text, "limit": 1, "lang": "en"}
    resp = requests.get(PHOTON_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    features = data.get("features") or []
    if not features:
        raise LocationNotFound(f"Could not geocode location: {text!r}")
    lon, lat = features[0]["geometry"]["coordinates"]
    return float(lat), float(lon)


def get_route(start, finish):
    """
    start, finish: (lat, lon) tuples.
    Returns dict:
      {
        "distance_miles": float,
        "duration_seconds": float,
        "coords": [(lat, lon), ...]   # full route geometry, in order
      }
    Makes exactly ONE call to the OSRM routing API.
    """
    base = settings.OSRM_BASE_URL.rstrip("/")
    coord_str = f"{start[1]},{start[0]};{finish[1]},{finish[0]}"  # OSRM wants lon,lat
    url = f"{base}/route/v1/driving/{coord_str}"
    params = {"overview": "full", "geometries": "geojson"}

    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"OSRM could not find a route: {data.get('code')}")

    route = data["routes"][0]
    distance_miles = route["distance"] / 1609.344
    duration_seconds = route["duration"]
    # geojson coords are [lon, lat] -- flip to (lat, lon) for consistency
    coords = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]

    return {
        "distance_miles": distance_miles,
        "duration_seconds": duration_seconds,
        "coords": coords,
    }