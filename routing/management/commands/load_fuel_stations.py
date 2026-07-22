import csv
import logging
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from routing.models import FuelStation
from routing.services.geocode import geocode_unique_cities

logger = logging.getLogger(__name__)

DEFAULT_CSV_PATH = Path(settings.BASE_DIR) / "data" / "fuel_prices.csv"
DEFAULT_CACHE_PATH = Path(settings.BASE_DIR) / "data" / "stations_geocoded.csv"


class Command(BaseCommand):
    help = (
        "One-time data load: reads the fuel prices CSV, geocodes each "
        "unique city/state (via Nominatim, ~1 req/sec), and populates the "
        "FuelStation table. Safe to re-run -- geocoding results are cached "
        "to data/stations_geocoded.csv so only new cities are looked up."
    )

    def add_arguments(self, parser):
        parser.add_argument("--csv", default=str(DEFAULT_CSV_PATH), help="Path to source CSV")
        parser.add_argument("--cache", default=str(DEFAULT_CACHE_PATH), help="Geocode cache CSV path")
        parser.add_argument(
            "--clear", action="store_true", help="Delete existing FuelStation rows first"
        )

    def handle(self, *args, **options):
        csv_path = options["csv"]
        cache_path = options["cache"]

        with open(csv_path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.stdout.write(f"Read {len(rows)} rows from {csv_path}")

        unique_pairs = sorted({(r["City"].strip(), r["State"].strip()) for r in rows})
        self.stdout.write(f"{len(unique_pairs)} unique city/state pairs to geocode")

        coords_by_city = geocode_unique_cities(unique_pairs, cache_path)

        if options["clear"]:
            deleted, _ = FuelStation.objects.all().delete()
            self.stdout.write(f"Cleared {deleted} existing FuelStation rows")

        to_create = []
        skipped = 0
        for r in rows:
            city, state = r["City"].strip(), r["State"].strip()
            coords = coords_by_city.get((city, state))
            if not coords:
                skipped += 1
                continue
            lat, lon = coords
            to_create.append(
                FuelStation(
                    opis_id=int(r["OPIS Truckstop ID"]),
                    name=r["Truckstop Name"].strip(),
                    address=r["Address"].strip(),
                    city=city,
                    state=state,
                    rack_id=int(r["Rack ID"]) if r["Rack ID"] else None,
                    retail_price=r["Retail Price"],
                    latitude=lat,
                    longitude=lon,
                )
            )

        FuelStation.objects.bulk_create(to_create, batch_size=1000)
        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {len(to_create)} fuel stations "
                f"({skipped} skipped -- city could not be geocoded)"
            )
        )
