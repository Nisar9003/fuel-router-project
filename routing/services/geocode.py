"""
One-time geocoding of fuel stations for the FuelStation table.

Design decision: the CSV's "Address" column is a highway-exit description
(e.g. "I-44, EXIT 283 & US-69"), not a real mailing address, so a standard
address geocoder can't reliably match it. Instead we geocode at the
City + State level and share the resulting coordinate across every station
in that city.

Provider: Photon (https://photon.komoot.io), a free, keyless geocoder built
on OpenStreetMap data. We use this instead of nominatim.openstreetmap.org
directly because Nominatim's public instance now blocks most scripted/
non-browser HTTP clients with a 403 (Cloudflare bot protection) -- Photon is
friendlier to programmatic bulk use.

This is run ONCE as a data-prep step (see: python manage.py
load_fuel_stations), never on the request path.
"""
import csv
import logging
import time

import requests

logger = logging.getLogger(__name__)

PHOTON_URL = "https://photon.komoot.io/api/"
HEADERS = {"User-Agent": "fuel-route-assessment/1.0 (contact: example@example.com)"}
REQUEST_DELAY_SECONDS = 0.5  # be a reasonable citizen of a free public service


def geocode_city_state(city: str, state: str):
    """Return (lat, lon) for a US city/state, or None if not found."""
    params = {
        "q": f"{city}, {state}, USA",
        "limit": 1,
        "lang": "en",
    }
    resp = requests.get(PHOTON_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    features = data.get("features") or []
    if not features:
        return None
    lon, lat = features[0]["geometry"]["coordinates"]
    return float(lat), float(lon)


def geocode_unique_cities(city_state_pairs, cache_path, progress_every=100):
    """
    Geocode a list of (city, state) tuples, writing results incrementally
    to cache_path (CSV: city,state,lat,lon) so an interrupted run can be
    resumed instead of re-querying already-geocoded cities.

    Returns dict {(city, state): (lat, lon)}.
    """
    results = {}
    already_done = set()

    try:
        with open(cache_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key = (row["city"], row["state"])
                results[key] = (float(row["lat"]), float(row["lon"]))
                already_done.add(key)
    except FileNotFoundError:
        pass

    to_fetch = [p for p in city_state_pairs if p not in already_done]
    logger.info(
        "%d city/state pairs already cached, %d left to geocode",
        len(already_done), len(to_fetch),
    )

    import os
    write_header = not os.path.exists(cache_path) or os.path.getsize(cache_path) == 0
    with open(cache_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(["city", "state", "lat", "lon"])

        failures = 0
        for i, (city, state) in enumerate(to_fetch, start=1):
            try:
                coords = geocode_city_state(city, state)
            except requests.RequestException as exc:
                logger.warning("Geocoding failed for %s, %s: %s", city, state, exc)
                coords = None
                failures += 1

            if coords:
                results[(city, state)] = coords
                writer.writerow([city, state, coords[0], coords[1]])
                f.flush()

            if i % progress_every == 0:
                logger.info("Geocoded %d/%d (%d failures so far)", i, len(to_fetch), failures)

            time.sleep(REQUEST_DELAY_SECONDS)

    return results