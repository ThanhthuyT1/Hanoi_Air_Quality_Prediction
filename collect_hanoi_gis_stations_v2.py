"""
Collect OpenAQ v3 monitoring locations around Hanoi and export CSV/GeoJSON.

Environment loading:
- Reads .env from the same folder as this script (project root).
- If not found, also checks backend/.env.
- OPENAQ_API_KEY must be defined in one of those files or in the shell environment.

Outputs:
  data/gis/openaq_hanoi_locations_raw.json
  data/gis/openaq_hanoi_locations.csv
  data/gis/stations.geojson

IMPORTANT:
- This uses a broad bounding box around Hanoi, not an exact administrative
  boundary polygon. Clip against an official Hanoi boundary GeoJSON before
  making claims about exact city coverage.
- OpenAQ only includes locations indexed by OpenAQ; this is not guaranteed
  to be every monitoring station operated by every organization.
"""

import csv
import json
import os
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent

# Load .env without printing secrets. Existing shell variables take precedence.
ROOT_ENV = PROJECT_DIR / ".env"
BACKEND_ENV = PROJECT_DIR / "backend" / ".env"

if ROOT_ENV.exists():
    load_dotenv(ROOT_ENV, override=False)
elif BACKEND_ENV.exists():
    load_dotenv(BACKEND_ENV, override=False)
else:
    # Also allow python-dotenv's normal parent-directory discovery.
    load_dotenv(override=False)

API_KEY = os.getenv("OPENAQ_API_KEY", "").strip()

API_URL = "https://api.openaq.org/v3/locations"

# WGS84 bounding box: min longitude, min latitude, max longitude, max latitude.
# Broad first-pass envelope around Hanoi; not an exact administrative clip.
HANOI_BBOX = "105.30,20.50,106.10,21.40"

# Existing project location IDs. These are location IDs, not sensor IDs.
PROJECT_LOCATION_IDS = {4946812, 4946813, 6123215}

OUT_DIR = PROJECT_DIR / "data" / "gis"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def get_sensor_parameters(location):
    sensors = location.get("sensors") or []
    parameters = sorted({
        (sensor.get("parameter") or {}).get("name")
        for sensor in sensors
        if (sensor.get("parameter") or {}).get("name")
    })
    return ", ".join(parameters), sensors


def main():
    if not API_KEY:
        print("ERROR: Cannot find OPENAQ_API_KEY.")
        print(f"Checked project .env: {ROOT_ENV}")
        print(f"Checked backend .env: {BACKEND_ENV}")
        print("\nAdd this line to the .env file:")
        print("OPENAQ_API_KEY=YOUR_NEW_OPENAQ_API_KEY")
        print("\nDo not include quotation marks unless your key requires them.")
        print("Then run: python collect_hanoi_gis_stations.py")
        sys.exit(1)

    session = requests.Session()
    session.headers.update({
        "X-API-Key": API_KEY,
        "Accept": "application/json",
        "User-Agent": "HanoiAirQualityGIS/1.0",
    })

    all_locations = []
    page = 1
    limit = 100

    print("Starting OpenAQ location collection...")
    print(f"Search bounding box: {HANOI_BBOX}")

    while True:
        params = {
            "bbox": HANOI_BBOX,
            "iso": "VN",
            "limit": limit,
            "page": page,
        }

        try:
            response = session.get(API_URL, params=params, timeout=45)
            if response.status_code in (401, 403):
                print("ERROR: OpenAQ rejected the API key (401/403).")
                print("Check that OPENAQ_API_KEY in .env is valid and active.")
                sys.exit(1)
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            print(f"ERROR: OpenAQ request failed: {exc}")
            sys.exit(1)
        except ValueError:
            print("ERROR: OpenAQ returned a response that is not valid JSON.")
            sys.exit(1)

        results = payload.get("results", [])
        if not results:
            break

        all_locations.extend(results)
        print(f"Fetched page {page}: {len(results)} locations")

        if len(results) < limit:
            break

        page += 1
        time.sleep(0.2)

    # De-duplicate and validate coordinates.
    unique_locations = {}
    for location in all_locations:
        location_id = location.get("id")
        coordinates = location.get("coordinates") or {}
        latitude = coordinates.get("latitude")
        longitude = coordinates.get("longitude")

        if location_id is None or latitude is None or longitude is None:
            continue

        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            continue

        if not (20.50 <= latitude <= 21.40 and 105.30 <= longitude <= 106.10):
            continue

        unique_locations[int(location_id)] = location

    rows = []
    features = []

    for location in unique_locations.values():
        coordinates = location.get("coordinates") or {}
        latitude = float(coordinates["latitude"])
        longitude = float(coordinates["longitude"])
        location_id = int(location["id"])
        parameter_names, sensors = get_sensor_parameters(location)

        row = {
            "location_id": location_id,
            "name": location.get("name") or "",
            "locality": location.get("locality") or "",
            "latitude": latitude,
            "longitude": longitude,
            "owner": (location.get("owner") or {}).get("name", ""),
            "provider": (location.get("provider") or {}).get("name", ""),
            "is_monitor": location.get("isMonitor", ""),
            "is_mobile": location.get("isMobile", ""),
            "parameters": parameter_names,
            "sensor_count": len(sensors),
            "datetime_first": (location.get("datetimeFirst") or {}).get("local", ""),
            "datetime_last": (location.get("datetimeLast") or {}).get("local", ""),
            "project_core_station": location_id in PROJECT_LOCATION_IDS,
        }
        rows.append(row)

        properties = dict(row)
        properties["sensors"] = [
            {
                "sensor_id": sensor.get("id"),
                "sensor_name": sensor.get("name"),
                "parameter": (sensor.get("parameter") or {}).get("name"),
                "units": (sensor.get("parameter") or {}).get("units"),
            }
            for sensor in sensors
        ]

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [longitude, latitude],
            },
            "properties": properties,
        })

    # Save raw API response for traceability.
    raw_path = OUT_DIR / "openaq_hanoi_locations_raw.json"
    raw_path.write_text(
        json.dumps(all_locations, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Save CSV.
    csv_path = OUT_DIR / "openaq_hanoi_locations.csv"
    fieldnames = [
        "location_id", "name", "locality", "latitude", "longitude",
        "owner", "provider", "is_monitor", "is_mobile", "parameters",
        "sensor_count", "datetime_first", "datetime_last",
        "project_core_station",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    # Save GeoJSON (coordinates are [longitude, latitude]).
    geojson = {
        "type": "FeatureCollection",
        "name": "openaq_hanoi_locations",
        "features": features,
    }
    geojson_path = OUT_DIR / "stations.geojson"
    geojson_path.write_text(
        json.dumps(geojson, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n=== COLLECTION SUMMARY ===")
    print(f"Raw API locations received: {len(all_locations)}")
    print(f"Unique locations with coordinates in bounding box: {len(rows)}")
    print(
        "Known project locations matched: "
        f"{sum(1 for row in rows if row['project_core_station'])}/3"
    )
    print("\nCreated files:")
    print(f"- {raw_path}")
    print(f"- {csv_path}")
    print(f"- {geojson_path}")
    print("\nReminder: bounding-box results need exact boundary verification.")


if __name__ == "__main__":
    main()
