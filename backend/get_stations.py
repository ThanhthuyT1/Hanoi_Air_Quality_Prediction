
import os
import requests
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv

# Doc API Key
ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")

if not API_KEY:
    raise ValueError("Khong tim thay API Key!")

# Cau hinh API
URL = "https://api.openaq.org/v3/locations"

HEADERS = {
    "X-API-Key": API_KEY
}

PARAMS = {
    "bbox": "105.65,20.55,106.05,21.25",
    "limit": 100,
    "page": 1
}

all_stations = []

try:
    while True:
        response = requests.get(
            URL,
            headers=HEADERS,
            params=PARAMS,
            timeout=30
        )

        response.raise_for_status()

        results = response.json().get("results", [])

        if not results:
            break

        for station in results:
            coordinates = station.get("coordinates") or {}

            all_stations.append({
                "location_id": station.get("id"),
                "station_name": station.get("name"),
                "latitude": coordinates.get("latitude"),
                "longitude": coordinates.get("longitude"),
                "timezone": station.get("timezone")
            })

        print("Da lay trang:", PARAMS["page"])

        if len(results) < PARAMS["limit"]:
            break

        PARAMS["page"] += 1

    df = pd.DataFrame(all_stations)

    output_dir = ROOT_DIR / "data" / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / "hanoi_stations.csv"

    df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nHOAN THANH THU THAP TRAM!")
    print("Tong so tram:", len(df))
    print("File:", output_file)

except requests.exceptions.RequestException as error:
    print("Loi API:", error)
