from pathlib import Path
from datetime import datetime, timezone
import csv
import json
import math
import shutil

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.validation import make_valid


# -------------------- Paths --------------------

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"

INPUT_PATH = DATA_DIR / "earthquakes.geojson"
CSV_PATH = DATA_DIR / "earthquakes.csv"
METADATA_PATH = DATA_DIR / "metadata.json"

RUN_ID = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
BACKUP_DIR = DATA_DIR / "backups" / RUN_ID

REMOVED_PATH = DATA_DIR / "earthquakes_removed_malaysia.geojson"
REPORT_PATH = DATA_DIR / "malaysia_removal_report.json"


# -------------------- Boundary sources --------------------

LAND_URL = (
    "https://raw.githubusercontent.com/"
    "nvkelso/natural-earth-vector/master/geojson/"
    "ne_10m_admin_0_countries.geojson"
)

MARINE_LAYER = (
    "https://services1.arcgis.com/ZdmoaKLXhx5EdwBs/"
    "ArcGIS/rest/services/MarineRegions_EEZ/FeatureServer/0"
)

# Include any maritime polygon associated with Malaysia,
# including shared polygons where Malaysia is listed.
MARINE_WHERE = (
    "ISO_TER1 = 'MYS' OR ISO_TER2 = 'MYS' OR ISO_TER3 = 'MYS' "
    "OR ISO_SOV1 = 'MYS' OR ISO_SOV2 = 'MYS' OR ISO_SOV3 = 'MYS' "
    "OR TERRITORY1 = 'Malaysia' OR TERRITORY2 = 'Malaysia' "
    "OR TERRITORY3 = 'Malaysia'"
)


# -------------------- HTTP session --------------------

session = requests.Session()

retry = Retry(
    total=4,
    backoff_factor=1,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
)

session.mount("https://", HTTPAdapter(max_retries=retry))
session.headers.update({
    "User-Agent": "Geonoryx-Earthquake-Spatial-Cleaning/1.0"
})


def download_json(url, parameters=None):
    response = session.get(
        url,
        params=parameters,
        timeout=(30, 180),
    )
    response.raise_for_status()

    result = response.json()

    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(
            "Boundary service error: "
            + json.dumps(result["error"], ensure_ascii=False)
        )

    return result


def write_json_atomic(path, value):
    temporary = path.with_name(path.name + ".tmp")

    temporary.write_text(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary.replace(path)


def polygon_geometry(feature):
    geometry = feature.get("geometry")

    if not geometry:
        raise RuntimeError("A boundary feature has no geometry.")

    result = make_valid(shape(geometry))

    if result.is_empty:
        raise RuntimeError("A boundary geometry is empty.")

    if result.geom_type not in ("Polygon", "MultiPolygon"):
        raise RuntimeError(
            f"Unexpected boundary geometry: {result.geom_type}"
        )

    return result


# -------------------- Load Malaysia land --------------------

def load_malaysia_land():
    print("Downloading detailed country boundaries...")

    collection = download_json(LAND_URL)

    matches = [
        feature
        for feature in collection.get("features", [])
        if (
            feature.get("properties", {}).get("ADM0_A3") == "MYS"
            or feature.get("properties", {}).get("ADMIN") == "Malaysia"
        )
    ]

    if not matches:
        raise RuntimeError(
            "Malaysia land polygon was not found. "
            "No earthquake data was changed."
        )

    return unary_union([
        polygon_geometry(feature)
        for feature in matches
    ])


# -------------------- Load Malaysia maritime polygons --------------------

def load_malaysia_maritime():
    print("Downloading Malaysia-associated maritime boundaries...")

    id_response = download_json(
        MARINE_LAYER + "/query",
        {
            "where": MARINE_WHERE,
            "returnIdsOnly": "true",
            "f": "json",
        },
    )

    object_ids = id_response.get("objectIds") or []

    if not object_ids:
        raise RuntimeError(
            "No Malaysia maritime polygons were returned. "
            "No earthquake data was changed."
        )

    features = []

    # Fetch by object ID to avoid silently truncated query results.
    for start in range(0, len(object_ids), 10):
        batch = object_ids[start:start + 10]

        response = download_json(
            MARINE_LAYER + "/query",
            {
                "objectIds": ",".join(map(str, batch)),
                "outFields": "*",
                "returnGeometry": "true",
                "outSR": "4326",
                "f": "geojson",
            },
        )

        if response.get("exceededTransferLimit"):
            raise RuntimeError(
                "The maritime response was truncated. "
                "No earthquake data was changed."
            )

        batch_features = response.get("features") or []

        if len(batch_features) != len(batch):
            raise RuntimeError(
                "Some maritime polygons were not returned. "
                "No earthquake data was changed."
            )

        features.extend(batch_features)

    geometries = [
        polygon_geometry(feature)
        for feature in features
    ]

    return unary_union(geometries), features


# -------------------- Export matching CSV --------------------

def write_csv(features):
    fields = [
        "event_id",
        "time_utc",
        "longitude",
        "latitude",
        "magnitude",
        "magnitude_type",
        "depth_km",
        "place",
        "url",
    ]

    temporary = CSV_PATH.with_name(CSV_PATH.name + ".tmp")

    with temporary.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for feature in features:
            properties = feature.get("properties") or {}
            coordinates = feature["geometry"]["coordinates"]

            writer.writerow({
                "event_id": properties.get(
                    "event_id", feature.get("id")
                ),
                "time_utc": properties.get("time_utc"),
                "longitude": coordinates[0],
                "latitude": coordinates[1],
                "magnitude": properties.get("magnitude"),
                "magnitude_type": properties.get("magnitude_type"),
                "depth_km": properties.get("depth_km"),
                "place": properties.get("place"),
                "url": properties.get("url"),
            })

    temporary.replace(CSV_PATH)


# -------------------- Main processing --------------------

def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Earthquake file not found: {INPUT_PATH}"
        )

    collection = json.loads(
        INPUT_PATH.read_text(encoding="utf-8")
    )

    if collection.get("type") != "FeatureCollection":
        raise RuntimeError("Input is not a GeoJSON FeatureCollection.")

    events = collection.get("features", [])

    if not events:
        raise RuntimeError("The input earthquake dataset is empty.")

    # Download and validate every required boundary before changing files.
    land = load_malaysia_land()
    maritime, maritime_features = load_malaysia_maritime()

    exclusion_geometry = make_valid(
        unary_union([land, maritime])
    )

    exclusion = prep(exclusion_geometry)
    land_test = prep(land)

    retained = []
    removed = []

    land_count = 0
    maritime_count = 0

    print(f"Checking {len(events):,} earthquake points...")

    for index, feature in enumerate(events, start=1):
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []

        if geometry.get("type") != "Point" or len(coordinates) < 2:
            raise RuntimeError(
                f"Invalid point geometry at feature {index}. "
                "No earthquake data was changed."
            )

        longitude, latitude = coordinates[:2]

        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in (longitude, latitude)
        ):
            raise RuntimeError(
                f"Invalid coordinates at feature {index}. "
                "No earthquake data was changed."
            )

        point = Point(longitude, latitude)

        # 'covers' also removes points directly on the exclusion boundary.
        if exclusion.covers(point):
            removed.append(feature)

            if land_test.covers(point):
                land_count += 1
            else:
                maritime_count += 1
        else:
            retained.append(feature)

        if index % 5000 == 0:
            print(f"Checked {index:,} / {len(events):,}")

    if not retained:
        raise RuntimeError(
            "All events would be removed. "
            "Processing stopped without changing the source files."
        )

    # Verify the final result before saving.
    remaining_inside = sum(
        exclusion.covers(
            Point(feature["geometry"]["coordinates"][:2])
        )
        for feature in retained
    )

    if remaining_inside:
        raise RuntimeError(
            "Verification failed. No earthquake data was changed."
        )

    metadata = {}

    if METADATA_PATH.exists():
        metadata = json.loads(
            METADATA_PATH.read_text(encoding="utf-8")
        )

    processed_at = datetime.now(timezone.utc).isoformat()

    report = {
        "processed_at_utc": processed_at,
        "input_events": len(events),
        "retained_events": len(retained),
        "removed_events": len(removed),
        "removed_on_malaysian_land": land_count,
        "removed_in_malaysia_associated_maritime_polygons": maritime_count,
        "remaining_inside_exclusion_geometry": remaining_inside,
        "land_source": LAND_URL,
        "maritime_source": MARINE_LAYER,
        "maritime_selection": MARINE_WHERE,
        "maritime_polygon_count": len(maritime_features),
        "shared_polygons_policy": (
            "Exclude a polygon if Malaysia is listed "
            "as any territory or sovereign."
        ),
    }

    # Keep a dated backup of every file being replaced.
    BACKUP_DIR.mkdir(parents=True, exist_ok=False)

    for path in (
        INPUT_PATH,
        CSV_PATH,
        METADATA_PATH,
        REMOVED_PATH,
        REPORT_PATH,
    ):
        if path.exists():
            shutil.copy2(path, BACKUP_DIR / path.name)

    cleaned_collection = {
        **collection,
        "features": retained,
    }

    # Avoid retaining an outdated collection-level bounding box.
    cleaned_collection.pop("bbox", None)

    metadata["valid_events"] = len(retained)
    metadata["malaysia_exclusion"] = report

    times = sorted(
        feature.get("properties", {}).get("time_utc")
        for feature in retained
        if feature.get("properties", {}).get("time_utc")
    )

    if times:
        metadata["first_event_utc"] = times[0]
        metadata["last_event_utc"] = times[-1]

    write_json_atomic(
        REMOVED_PATH,
        {
            "type": "FeatureCollection",
            "features": removed,
        },
    )

    write_json_atomic(REPORT_PATH, report)
    write_csv(retained)
    write_json_atomic(METADATA_PATH, metadata)

    # Replace the WebGIS input only after the other exports succeed.
    write_json_atomic(INPUT_PATH, cleaned_collection)

    print("\nCOMPLETED")
    print(f"Original points : {len(events):,}")
    print(f"Removed on land : {land_count:,}")
    print(f"Removed at sea  : {maritime_count:,}")
    print(f"Remaining      : {len(retained):,}")
    print(f"Verification   : {remaining_inside} points inside exclusion area")
    print(f"Backup folder  : {BACKUP_DIR}")
    print("\nRefresh the WebGIS using Ctrl + F5.")


if __name__ == "__main__":
    main()