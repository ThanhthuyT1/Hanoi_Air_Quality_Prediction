"""
Download current Hanoi commune/ward boundaries (post-2025 administrative structure).

Source documentation:
https://www.tinhthanhpho.com/en/api-docs
Documented path pattern: /data/wards-{province code}.geojson
Hanoi province code: 01

Output: data/gis/hanoi_wards.geojson
"""
import json
from pathlib import Path
import requests

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_DIR / "data" / "gis" / "hanoi_wards.geojson"
URL = "https://www.tinhthanhpho.com/data/wards-01.geojson"

def main():
    print("Downloading Hanoi commune/ward boundary GeoJSON...")
    response = requests.get(URL, headers={"Accept": "application/geo+json, application/json"}, timeout=90)
    response.raise_for_status()
    data = response.json()

    if data.get("type") != "FeatureCollection":
        raise SystemExit("Downloaded content is not a GeoJSON FeatureCollection.")

    features = data.get("features", [])
    if not features:
        raise SystemExit("GeoJSON has no features; verify the source URL.")

    # Keep only polygon features and preserve original source properties.
    data["features"] = [
        feature for feature in features
        if feature.get("geometry", {}).get("type") in ("Polygon", "MultiPolygon")
    ]
    if not data["features"]:
        raise SystemExit("No Polygon/MultiPolygon features found.")

    data["source"] = "TinhThanhPho.com open administrative boundary data"
    data["version"] = "2026.10.8"
    data["administrative_level"] = "Commune/Ward (post-2025)"
    data["attribution"] = "TinhThanhPho.com, CC BY 4.0"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    print(f"Saved: {OUTPUT}")
    print(f"Polygon features: {len(data['features'])}")
    print("Expected Hanoi count from the 2025 administrative list: 126 units.")
    print("If count differs, inspect source metadata before using in the report.")

if __name__ == "__main__":
    main()
