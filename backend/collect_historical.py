
from pathlib import Path
import os
import time

import requests
import pandas as pd
from dotenv import load_dotenv


# ==================================================
# 1. CẤU HÌNH
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3/sensors"

START_DATE = "2026-10-06T00:00:00Z"
END_DATE = "2026-11-05T23:59:59Z"

OUTPUT_DIR = ROOT_DIR / "data" / "raw"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "hanoi_pm25_history.csv"

LIMIT = 1000


# ==================================================
# 2. DANH SÁCH SENSOR
# ==================================================

SENSORS = {
    13502151: {
        "location_id": 4946812,
        "station_name": "Công viên Nhân Chính"
    },
    13502154: {
        "location_id": 4946813,
        "station_name": "Đường Giải Phóng - ĐHBK"
    },
    14581375: {
        "location_id": 6123215,
        "station_name": "Dragon"
    }
}


# ==================================================
# 3. KIỂM TRA API KEY
# ==================================================

if not API_KEY:
    raise ValueError(
        "Không tìm thấy OPENAQ_API_KEY trong file .env"
    )

HEADERS = {
    "X-API-Key": API_KEY
}


# ==================================================
# 4. LẤY DỮ LIỆU TỪ MỘT SENSOR
# ==================================================

def get_sensor_measurements(sensor_id, station_info):

    all_records = []
    page = 1

    print(
        f"\nĐang lấy dữ liệu: "
        f"{station_info['station_name']}"
    )

    while True:

        params = {
            "datetime_from": START_DATE,
            "datetime_to": END_DATE,
            "limit": LIMIT,
            "page": page
        }

        try:
            response = requests.get(
                f"{BASE_URL}/{sensor_id}/measurements",
                headers=HEADERS,
                params=params,
                timeout=30
            )

            if response.status_code == 429:
                print("API giới hạn yêu cầu. Chờ 10 giây...")
                time.sleep(10)
                continue

            response.raise_for_status()

            data = response.json()
            results = data.get("results", [])

            if not results:
                break

            for item in results:

                period = item.get("period") or {}

                datetime_from = (
                    period.get("datetimeFrom") or {}
                )

                datetime_to = (
                    period.get("datetimeTo") or {}
                )

                parameter = item.get("parameter") or {}

                all_records.append({
                    "location_id": station_info["location_id"],
                    "station_name": station_info["station_name"],
                    "sensor_id": sensor_id,
                    "datetime_utc": datetime_from.get("utc"),
                    "datetime_to_utc": datetime_to.get("utc"),
                    "pm25": item.get("value"),
                    "units": parameter.get("units")
                })

            print(
                f"Trang {page}: "
                f"{len(results)} bản ghi"
            )

            # Nếu số kết quả ít hơn LIMIT,
            # đây là trang cuối cùng.
            if len(results) < LIMIT:
                break

            page += 1
            time.sleep(0.2)

        except requests.exceptions.RequestException as error:
            print(f"Lỗi khi gọi API: {error}")
            break

    print(
        f"Tổng bản ghi của sensor {sensor_id}: "
        f"{len(all_records)}"
    )

    return all_records


# ==================================================
# 5. THU THẬP TẤT CẢ SENSOR
# ==================================================

def collect_all_sensors():

    records = []

    for sensor_id, station_info in SENSORS.items():

        sensor_records = get_sensor_measurements(
            sensor_id,
            station_info
        )

        records.extend(sensor_records)

    return records


# ==================================================
# 6. LÀM SẠCH DỮ LIỆU CƠ BẢN
# ==================================================

def clean_data(records):

    if not records:
        raise ValueError(
            "Không thu thập được dữ liệu nào. "
            "Hãy kiểm tra API Key và khoảng thời gian."
        )

    df = pd.DataFrame(records)

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
        utc=True,
        errors="coerce"
    )

    df["datetime_to_utc"] = pd.to_datetime(
        df["datetime_to_utc"],
        utc=True,
        errors="coerce"
    )

    df["pm25"] = pd.to_numeric(
        df["pm25"],
        errors="coerce"
    )

    df = df.dropna(
        subset=["sensor_id", "datetime_utc", "pm25"]
    )

    df = df[df["pm25"] >= 0]

    df = df.drop_duplicates(
        subset=["sensor_id", "datetime_utc"]
    )

    df = df.sort_values(
        ["sensor_id", "datetime_utc"]
    )

    return df


# ==================================================
# 7. THỐNG KÊ DỮ LIỆU
# ==================================================

def show_statistics(df):

    print("\n========== KẾT QUẢ THU THẬP ==========")

    print(f"Tổng số bản ghi: {len(df)}")

    print(
        f"Số trạm: {df['location_id'].nunique()}"
    )

    print(
        f"Thời gian đầu: {df['datetime_utc'].min()}"
    )

    print(
        f"Thời gian cuối: {df['datetime_utc'].max()}"
    )

    print("\nTHỐNG KÊ THEO TRẠM:")

    stats = (
        df.groupby("station_name")["pm25"]
        .agg(
            count="count",
            mean="mean",
            min="min",
            max="max"
        )
        .round(2)
    )

    print(stats.to_string())


# ==================================================
# 8. CHƯƠNG TRÌNH CHÍNH
# ==================================================

def main():

    print("BẮT ĐẦU THU THẬP DỮ LIỆU LỊCH SỬ PM2.5")

    print(f"Từ ngày: {START_DATE}")
    print(f"Đến ngày: {END_DATE}")

    records = collect_all_sensors()

    df = clean_data(records)

    df.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    show_statistics(df)

    print("\nĐÃ LƯU DỮ LIỆU TẠI:")
    print(OUTPUT_FILE)


if __name__ == "__main__":
    main()
