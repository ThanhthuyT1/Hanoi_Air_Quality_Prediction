
import os
import requests
import pandas as pd

from pathlib import Path
from dotenv import load_dotenv


# Đường dẫn thư mục gốc
ROOT_DIR = Path(__file__).resolve().parents[1]

# Đọc API Key từ .env
load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY
}


def get_sensors(location_id):
    """Lấy danh sách cảm biến của một trạm."""

    url = f"{BASE_URL}/locations/{location_id}/sensors"

    params = {
        "limit": 100,
        "page": 1
    }

    all_sensors = []

    while True:
        response = requests.get(
            url,
            headers=HEADERS,
            params=params,
            timeout=30
        )

        response.raise_for_status()

        data = response.json()
        results = data.get("results", [])

        all_sensors.extend(results)

        if len(results) < params["limit"]:
            break

        params["page"] += 1

    return all_sensors


def main():

    if not API_KEY:
        print("Không tìm thấy API Key!")
        return

    # Đọc danh sách trạm
    input_file = ROOT_DIR / "data/raw/hanoi_stations.csv"

    stations = pd.read_csv(input_file)

    all_sensors = []

    print("Tổng số trạm:", len(stations))

    for index, station in stations.iterrows():

        location_id = int(station["location_id"])
        station_name = station["station_name"]

        print(
            f"\nĐang xử lý {index + 1}/{len(stations)}: "
            f"{station_name}"
        )

        try:
            sensors = get_sensors(location_id)

            for sensor in sensors:

                parameter = sensor.get("parameter", {})

                first_time = sensor.get("datetimeFirst") or {}
                last_time = sensor.get("datetimeLast") or {}

                all_sensors.append({
                    "location_id": location_id,
                    "station_name": station_name,
                    "sensor_id": sensor.get("id"),
                    "sensor_name": sensor.get("name"),
                    "parameter_id": parameter.get("id"),
                    "parameter_name": parameter.get("name"),
                    "units": parameter.get("units"),
                    "datetime_first": first_time.get("utc"),
                    "datetime_last": last_time.get("utc")
                })

            print("Số sensor:", len(sensors))

        except requests.exceptions.RequestException as error:
            print("Lỗi API:", error)

    # Lưu CSV
    output_file = ROOT_DIR / "data/raw/hanoi_sensors.csv"

    sensors_df = pd.DataFrame(all_sensors)

    sensors_df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nĐÃ HOÀN THÀNH!")
    print("Tổng số sensor:", len(sensors_df))
    print("File lưu tại:", output_file)

    if not sensors_df.empty:
        print("\nThống kê thông số đo:")
        print(sensors_df["parameter_name"].value_counts())


if __name__ == "__main__":
    main()
