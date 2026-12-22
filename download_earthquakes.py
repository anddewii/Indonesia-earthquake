from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
import calendar
import csv
import json
import math
import time

# -------------------- Configuration --------------------

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"

START_YEAR = 2000
MIN_MAGNITUDE = 4.5

BOUNDS = {
    "minlongitude": 94,
    "maxlongitude": 142,
    "minlatitude": -12,
    "maxlatitude": 8,
}

API_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
PAGE_SIZE = 20000

# Set to True to refresh the entire catalog.
FORCE_REFRESH = False

NOW = datetime.now(timezone.utc)
DATA_DIR.mkdir(parents=True, exist_ok=True)
RAW_DIR.mkdir(parents=True, exist_ok=True)


def iso_utc(value):
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def request_json(parameters):
    url = API_URL + "?" + urlencode(parameters)

    for attempt in range(5):
        request = Request(
            url,
            headers={"User-Agent": "Geonoryx-EarthquakeMap/1.0"},
        )

        try:
            with urlopen(request, timeout=120) as response:
                if response.status == 204:
                    return {"features": []}
                return json.load(response)

        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 4:
                raise
            delay = min(60, 2 ** (attempt + 1))
            print(f"HTTP {error.code}. Retrying in {delay} seconds...")
            time.sleep(delay)

        except (URLError, TimeoutError):
            if attempt == 4:
                raise
            delay = min(60, 2 ** (attempt + 1))
            print(f"Connection error. Retrying in {delay} seconds...")
            time.sleep(delay)


def next_month(value):
    if value.month == 12:
        return datetime(value.year + 1, 1, 1, tzinfo=timezone.utc)
    return datetime(value.year, value.month + 1, 1, tzinfo=timezone.utc)


def download_period(start, end):
    features = []
    offset = 1

    while True:
        parameters = {
            "format": "geojson",
            "starttime": iso_utc(start),
            "endtime": iso_utc(end),
            "minmagnitude": MIN_MAGNITUDE,
            "eventtype": "earthquake",
            "orderby": "time-asc",
            "limit": PAGE_SIZE,
            "offset": offset,
            **BOUNDS,
        }

        page = request_json(parameters).get("features", [])
        features.extend(page)

        if len(page) < PAGE_SIZE:
            break

        offset += PAGE_SIZE
        time.sleep(0.3)

    return features


def finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def main():
    all_events = {}

    current_month = datetime(NOW.year, NOW.month, 1, tzinfo=timezone.utc)
    refresh_from = current_month

    for _ in range(3):
        refresh_from = refresh_from.replace(day=1)
        previous_day = refresh_from.timestamp() - 86400
        previous = datetime.fromtimestamp(previous_day, timezone.utc)
        refresh_from = previous.replace(day=1)

    start = datetime(START_YEAR, 1, 1, tzinfo=timezone.utc)

    while start < NOW:
        end = min(next_month(start), NOW)
        cache_path = RAW_DIR / f"{start:%Y_%m}.json"

        use_cache = (
            cache_path.exists()
            and start < refresh_from
            and not FORCE_REFRESH
        )

        if use_cache:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))

            # Refresh cached files if configuration has changed.
            use_cache = (
                payload.get("bounds") == BOUNDS
                and payload.get("minimum_magnitude") == MIN_MAGNITUDE
            )

        if use_cache:
            features = payload["features"]
            print(f"Cached {start:%Y-%m}: {len(features):,} events")
        else:
            features = download_period(start, end)
            write_json(
                cache_path,
                {
                    "retrieved_at": iso_utc(datetime.now(timezone.utc)),
                    "bounds": BOUNDS,
                    "minimum_magnitude": MIN_MAGNITUDE,
                    "features": features,
                },
            )
            print(f"Downloaded {start:%Y-%m}: {len(features):,} events")
            time.sleep(0.3)

        for feature in features:
            event_id = feature.get("id")
            if event_id:
                all_events[event_id] = feature

        start = next_month(start)

    cleaned = []
    rejected = []
    missing_depth = 0

    for event_id, feature in all_events.items():
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []

        magnitude = properties.get("mag")
        timestamp = properties.get("time")

        if (
            geometry.get("type") != "Point"
            or len(coordinates) < 2
            or not finite_number(coordinates[0])
            or not finite_number(coordinates[1])
            or not finite_number(magnitude)
            or not finite_number(timestamp)
        ):
            rejected.append({"event_id": event_id, "reason": "Invalid required values"})
            continue

        longitude, latitude = coordinates[:2]

        if not (
            BOUNDS["minlongitude"] <= longitude <= BOUNDS["maxlongitude"]
            and BOUNDS["minlatitude"] <= latitude <= BOUNDS["maxlatitude"]
            and magnitude >= MIN_MAGNITUDE
        ):
            continue

        try:
            event_time = datetime.fromtimestamp(timestamp / 1000, timezone.utc)
        except (ValueError, OverflowError, OSError):
            rejected.append({"event_id": event_id, "reason": "Invalid event time"})
            continue

        if not (
            datetime(START_YEAR, 1, 1, tzinfo=timezone.utc)
            <= event_time <= NOW
        ):
            continue

        depth = coordinates[2] if len(coordinates) > 2 else None

        if not finite_number(depth):
            depth = None
            missing_depth += 1

        cleaned.append(
            {
                "type": "Feature",
                "id": event_id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [longitude, latitude],
                },
                "properties": {
                    "event_id": event_id,
                    "time_utc": iso_utc(event_time),
                    "magnitude": magnitude,
                    "magnitude_type": properties.get("magType"),
                    "depth_km": depth,
                    "place": properties.get("place") or "Location unavailable",
                    "url": properties.get("url"),
                },
            }
        )

    cleaned.sort(key=lambda item: item["properties"]["time_utc"])

    if not cleaned:
        raise RuntimeError("No valid earthquakes were found. No final output was written.")

    write_json(
        DATA_DIR / "earthquakes.geojson",
        {"type": "FeatureCollection", "features": cleaned},
    )

    fields = [
        "event_id", "time_utc", "longitude", "latitude",
        "magnitude", "magnitude_type", "depth_km", "place", "url",
    ]

    with (DATA_DIR / "earthquakes.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for feature in cleaned:
            longitude, latitude = feature["geometry"]["coordinates"]
            writer.writerow(
                {
                    **feature["properties"],
                    "longitude": longitude,
                    "latitude": latitude,
                }
            )

    write_json(
        DATA_DIR / "metadata.json",
        {
            "title": "Indonesia Earthquakes",
            "source": "USGS Earthquake Catalog",
            "source_url": API_URL,
            "retrieval_cutoff_utc": iso_utc(NOW),
            "processing_completed_utc": iso_utc(datetime.now(timezone.utc)),
            "requested_start_utc": f"{START_YEAR}-01-01T00:00:00Z",
            "minimum_magnitude": MIN_MAGNITUDE,
            "bounds": BOUNDS,
            "spatial_scope": "Bounding box: Indonesia and surrounding waters",
            "valid_events": len(cleaned),
            "rejected_events": len(rejected),
            "missing_depth_events": missing_depth,
            "first_event_utc": cleaned[0]["properties"]["time_utc"],
            "last_event_utc": cleaned[-1]["properties"]["time_utc"],
            "note": (
                "Historical cache is reused except for recent months. "
                "Set FORCE_REFRESH=True for a full catalog refresh."
            ),
        },
    )

    write_json(DATA_DIR / "rejected_events.json", rejected)

    print(f"\nCompleted: {len(cleaned):,} valid earthquakes")
    print(f"Missing depth: {missing_depth:,}")
    print(f"Rejected events: {len(rejected):,}")
    print(f"Output directory: {DATA_DIR}")


if __name__ == "__main__":
    main()