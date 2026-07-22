# Fuel Route API

Given a start and finish location in the USA, returns the driving route plus
a cost-minimal set of fuel stops (respecting a 500-mile max vehicle range),
and the total fuel cost for the trip (at 10 mpg).

## Architecture

```
POST /api/route/  {"start": "...", "finish": "..."}
        |
        v
1. Resolve start/finish -> lat/lon
   (skipped if you pass {"lat":.., "lon":..} directly)
2. ONE call to OSRM (free, public routing engine) for the route geometry
   + total distance
3. In-process: match pre-geocoded FuelStation rows to the route corridor
   (numpy vectorized haversine, no external calls)
4. In-process: greedy optimizer picks the cheapest valid set of fuel stops
        |
        v
JSON: route geometry, fuel stops, total cost
```

**Why this design keeps it fast and keeps external calls to a minimum:**
fuel station geocoding happens **once**, offline, as a data-load step
(`load_fuel_stations` management command) — not on the request path. Each
API request makes at most 1–3 external calls total (1 routing call, plus up
to 2 geocoding calls only if you pass place names instead of coordinates),
and all of the "optimal fuel stop" computation is local (numpy + a greedy
algorithm), which is why it responds quickly.

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env

python manage.py migrate

# One-time data load: geocodes ~3,900 unique city/state pairs from the
# fuel prices CSV via Nominatim (free, no key) at 1 req/sec, then loads
# all ~8,150 stations into the DB. Takes ~60-70 minutes the first time;
# safe to re-run/resume (results are cached in data/stations_geocoded.csv).
python manage.py load_fuel_stations

python manage.py runserver
```

## Try it

```bash
curl -X POST http://localhost:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Chicago, IL", "finish": "Dallas, TX"}'
```

You can also pass coordinates directly (skips geocoding entirely):

```json
{"start": {"lat": 41.8781, "lon": -87.6298}, "finish": {"lat": 32.7767, "lon": -96.7970}}
```

Response shape:

```json
{
  "distance_miles": 967.4,
  "duration_hours": 14.2,
  "route_geometry": [{"lat": ..., "lon": ...}, ...],
  "fuel_stops": [
    {
      "name": "PILOT TRAVEL CENTER #1243",
      "city": "Gila Bend", "state": "AZ",
      "location": {"lat": ..., "lon": ...},
      "price_per_gallon": 3.899,
      "distance_along_route_miles": 462.1,
      "gallons_purchased": 41.2,
      "cost": 160.68
    }
  ],
  "total_fuel_cost": 268.55,
  "total_gallons_purchased": 96.7,
  "assumptions": [ "..." ]
}
```

## Key design decisions / assumptions (mention these in the Loom)

1. **Geocoding strategy**: the CSV's "Address" column is a highway-exit
   description (e.g. `I-44, EXIT 283 & US-69`), not a real mailing address,
   so a street-level geocoder can't reliably match it. Stations are instead
   geocoded at the **city/state** level (via Nominatim/OpenStreetMap, free
   & keyless), which cuts ~8,150 lookups down to ~3,900 unique cities and
   is accurate enough to know which highway corridor a station sits on.
2. **Vehicle starts with a full tank**, so the first leg (up to 500 miles)
   never requires a stop — `total_fuel_cost` reflects fuel purchased along
   the route, not the (already-full) starting tank.
3. **Route matching**: a station counts as "on the route" if it's within
   `ROUTE_CORRIDOR_BUFFER_MILES` (default 3 miles) of the route polyline.
4. **Optimizer**: greedy algorithm — at each forced stop, drive to the
   cheapest reachable station; there, buy just enough fuel to reach a
   cheaper station within the next full tank's range, or fill up
   completely if there isn't one. This is the standard optimal-substructure
   greedy for "minimum cost refueling with a bounded tank."
5. **Routing engine**: [OSRM](http://project-osrm.org/)'s free public demo
   server — no API key required. For production use you'd self-host OSRM
   (`OSRM_BASE_URL` is configurable via `.env`) since the public demo isn't
   meant for heavy production traffic.

## Tests

```bash
python manage.py test
```

Covers the optimizer's core logic (no-stop, single-stop, partial-fill,
infeasible-gap cases) and the API endpoint (with external calls mocked so
tests run offline and fast).

## Project layout

```
fuel_router/          Django project (settings, urls)
routing/
  models.py            FuelStation
  views.py              POST /api/route/
  serializers.py        request validation
  services/
    routing_client.py   OSRM call + free-text geocoding
    station_matcher.py   route-corridor matching (numpy, in-process)
    fuel_optimizer.py    the greedy cost-minimization algorithm
    geocode.py           one-time bulk geocoding for data load
  management/commands/
    load_fuel_stations.py
data/
  fuel_prices.csv        source data (as provided)
```

## Still TODO before submitting to Spotter

- [ ] Push this to a public (or shared-access) GitHub repo
- [ ] Record a ≤5 min Loom: hit the endpoint in Postman with a couple of
      routes (e.g. a short one with 0 stops, a long one like
      Los Angeles, CA → New York, NY with multiple stops), then walk
      through `views.py` → `station_matcher.py` → `fuel_optimizer.py`
- [ ] Reply to Ena's email with the GitHub link + Loom link
