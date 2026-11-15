
import os
import requests
import pandas as pd

from pathlib import Path
from dotenv import load_dotenv


# ==================================================
# 1. CẤU HÌNH PROJECT
# ==================================================

ROOT_DIR = Path(__file__).resolve().parents[1]

load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")

BASE_URL = "https://api.openaq.org/v3"

HEADERS = {
    "X-API-Key": API_KEY,
    "Accept": "application/json"
}

# Khoảng thời gian thu thập dữ liệu (UTC)
DATE_FROM = "2026-10-29T00:00:00Z"
DATE_TO = "2026-11-05T23:59:59Z"

# Danh sách sensor PM2.5 cần thu thập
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

# Số bản ghi tối đa mỗi trang
LIMIT = 1000


# ==================================================
# 2. HÀM LẤY DỮ LIỆU MEASUREMENTS
# ==================================================

def get_measurements(sensor_id, station_name, location_id):
    """
    Lấy toàn bộ dữ liệu PM2.5 của một sensor
    trong khoảng thời gian đã cấu hình.
    """

    url = f"{BASE_URL}/sensors/{sensor_id}/measurements"

    params = {
        "datetime_from": DATE_FROM,
        "datetime_to": DATE_TO,
        "limit": LIMIT,
        "page": 1
    }

    all_results = []

    while True:

        try:
            response = requests.get(
                url,
                headers=HEADERS,
                params=params,
                timeout=30
            )

            # Kiểm tra lỗi HTTP
            response.raise_for_status()

            data = response.json()

            results = data.get("results", [])

            print(
                f"{station_name} - Trang {params['page']}: "
                f"{len(results)} bản ghi"
            )

            # Xử lý từng bản ghi
            for item in results:

                period = item.get("period") or {}

                datetime_info = (
                    period.get("datetimeFrom") or {}
                )

                parameter = item.get("parameter") or {}

                all_results.append({

                    "location_id": location_id,

                    "station_name": station_name,

                    "sensor_id": sensor_id,

                    "datetime_utc": datetime_info.get("utc"),

                    "pm25": item.get("value"),

                    "units": parameter.get("units")

                })

            # Dừng khi không còn trang tiếp theo
            if len(results) < LIMIT:
                break

            params["page"] += 1

        except requests.exceptions.Timeout:
            raise RuntimeError(
                f"Timeout khi lấy dữ liệu trạm {station_name}"
            )

        except requests.exceptions.ConnectionError:
            raise RuntimeError(
                f"Không thể kết nối OpenAQ tại {station_name}"
            )

        except requests.exceptions.HTTPError as error:

            if response.status_code == 401:
                raise RuntimeError("API Key không hợp lệ (401).")

            elif response.status_code == 403:
                raise RuntimeError("Không có quyền truy cập API (403).")

            elif response.status_code == 429:
                raise RuntimeError(
                    "Đã vượt giới hạn truy vấn API (429)."
                )

            raise RuntimeError(
                f"Lỗi HTTP tại {station_name}: {error}"
            )

        except requests.exceptions.RequestException as error:
            raise RuntimeError(
                f"Lỗi API tại {station_name}: {error}"
            )

    return all_results


# ==================================================
# 3. HÀM THU THẬP TẤT CẢ SENSOR
# ==================================================

def collect_all_data():

    all_data = []

    print("=" * 60)
    print("BẮT ĐẦU THU THẬP DỮ LIỆU PM2.5")
    print("=" * 60)

    print("Từ:", DATE_FROM)
    print("Đến:", DATE_TO)

    for sensor_id, station_info in SENSORS.items():

        location_id = station_info["location_id"]

        station_name = station_info["station_name"]

        print("\nĐang lấy dữ liệu:", station_name)

        print("Location ID:", location_id)
        print("Sensor ID:", sensor_id)

        try:

            data = get_measurements(
                sensor_id,
                station_name,
                location_id
            )

            all_data.extend(data)

            print("Tổng bản ghi:", len(data))

        except RuntimeError as error:

            print("LỖI:", error)

    return all_data


# ==================================================
# 4. HÀM KIỂM TRA VÀ LÀM SẠCH CƠ BẢN
# ==================================================

def process_data(all_data):

    if not all_data:
        print("\nKhông có dữ liệu để xử lý!")
        return pd.DataFrame()

    df = pd.DataFrame(all_data)

    print("\nĐang xử lý dữ liệu...")

    # Chuyển đổi thời gian sang datetime UTC
    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
        utc=True,
        errors="coerce"
    )

    # Chuyển PM2.5 về kiểu số
    df["pm25"] = pd.to_numeric(
        df["pm25"],
        errors="coerce"
    )

    # Loại bỏ bản ghi thiếu thông tin quan trọng
    df = df.dropna(
        subset=[
            "location_id",
            "station_name",
            "sensor_id",
            "datetime_utc",
            "pm25"
        ]
    )

    # Loại bỏ giá trị PM2.5 âm
    df = df[df["pm25"] >= 0]

    # Loại bỏ bản ghi trùng
    df = df.drop_duplicates(
        subset=[
            "sensor_id",
            "datetime_utc"
        ]
    )

    # Sắp xếp theo sensor và thời gian
    df = df.sort_values(
        by=[
            "sensor_id",
            "datetime_utc"
        ]
    )

    return df


# ==================================================
# 5. HÀM LƯU DỮ LIỆU CSV
# ==================================================

def save_data(df):

    if df.empty:
        print("Không có dữ liệu hợp lệ để lưu.")
        return

    output_dir = ROOT_DIR / "data" / "raw"

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    output_file = output_dir / "hanoi_pm25_recent.csv"

    df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nĐÃ LƯU FILE THÀNH CÔNG!")
    print("Đường dẫn:", output_file)


# ==================================================
# 6. HÀM THỐNG KÊ DỮ LIỆU
# ==================================================

def show_statistics(df):

    if df.empty:
        return

    print("\n" + "=" * 60)
    print("THỐNG KÊ DỮ LIỆU PM2.5")
    print("=" * 60)

    print("Tổng số bản ghi:", len(df))

    print(
        "Số trạm:",
        df["location_id"].nunique()
    )

    print(
        "Số sensor:",
        df["sensor_id"].nunique()
    )

    print(
        "Thời gian đầu:",
        df["datetime_utc"].min()
    )

    print(
        "Thời gian cuối:",
        df["datetime_utc"].max()
    )

    print("\nThống kê theo trạm:")

    statistics = df.groupby(
        "station_name"
    )["pm25"].agg([
        "count",
        "min",
        "max",
        "mean",
        "std"
    ])

    print(statistics.round(2).to_string())

    print("\nĐơn vị đo:")

    print(df["units"].value_counts())


# ==================================================
# 7. CHƯƠNG TRÌNH CHÍNH
# ==================================================

def main():

    if not API_KEY:

        raise ValueError(
            "Không tìm thấy OPENAQ_API_KEY trong file .env"
        )

    # Thu thập dữ liệu
    all_data = collect_all_data()

    # Xử lý dữ liệu
    df = process_data(all_data)

    if df.empty:

        print("\nKhông thu thập được dữ liệu hợp lệ.")

        return

    # Lưu CSV
    save_data(df)

    # Thống kê
    show_statistics(df)

    print("\n" + "=" * 60)
    print("HOÀN THÀNH THU THẬP DỮ LIỆU!")
    print("=" * 60)


if __name__ == "__main__":
    main()
