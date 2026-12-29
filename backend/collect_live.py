import os
import sys
import sqlite3
import requests

from pathlib import Path
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

API_KEY = os.getenv("OPENAQ_API_KEY")
DB_PATH = ROOT_DIR / "data" / "live" / "openaq_live.db"

BASE_URL = "https://api.openaq.org/v3/sensors"

SENSORS = {
    13502151: "Công viên Nhân Chính",
    13502154: "Đường Giải Phóng - ĐHBK",
    14581375: "Dragon"
}


def parse_utc(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    ).astimezone(timezone.utc)


def fetch_sensor(sensor_id, start, end):
    records = []
    page = 1

    while True:
        response = requests.get(
            f"{BASE_URL}/{sensor_id}/measurements",
            headers={"X-API-Key": API_KEY},
            params={
                "datetime_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "datetime_to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "limit": 1000,
                "page": page
            },
            timeout=30
        )

        response.raise_for_status()
        batch = response.json().get("results", [])
        records.extend(batch)

        if len(batch) < 1000:
            break

        page += 1

    return records


def main():
    if not API_KEY:
        raise RuntimeError(
            "Không tìm thấy OPENAQ_API_KEY trong .env"
        )

    apply_mode = "--apply" in sys.argv

    now = datetime.now(timezone.utc)
    fallback_start = now - timedelta(days=7)

    conn = sqlite3.connect(DB_PATH, timeout=20)

    try:
        total_candidates = 0
        total_inserted = 0

        for sensor_id, name in SENSORS.items():
            print(f"\nĐang xử lý: {name} ({sensor_id})")

            # Truy vấn tăng dần: lấy lùi 6 giờ từ bản ghi mới nhất
            # để bổ sung các phép đo OpenAQ cập nhật trễ.
            latest_row = conn.execute(
                "SELECT MAX(datetime_utc) FROM pm25_hourly WHERE sensor_id = ?",
                (sensor_id,)
            ).fetchone()

            if latest_row and latest_row[0]:
                start = parse_utc(latest_row[0]) - timedelta(hours=6)
            else:
                start = fallback_start

            print("Thời điểm bắt đầu truy vấn:", start.isoformat())

            records = fetch_sensor(sensor_id, start, now)
            valid = {}

            for item in records:
                period = item.get("period") or {}
                dt_from = (period.get("datetimeFrom") or {}).get("utc")
                dt_to = (period.get("datetimeTo") or {}).get("utc")
                parameter = item.get("parameter") or {}

                if parameter.get("name") != "pm25":
                    continue

                if not dt_from or not dt_to:
                    continue

                if period.get("interval") != "01:00:00":
                    continue

                try:
                    timestamp_dt = parse_utc(dt_from)
                    end_dt = parse_utc(dt_to)
                    value = float(item["value"])
                except (TypeError, ValueError, KeyError):
                    continue

                # Chỉ lấy mốc bắt đầu đúng đầu giờ.
                if timestamp_dt.minute != 0 or timestamp_dt.second != 0:
                    continue

                # Chỉ lấy khoảng đo đủ một giờ và đã kết thúc.
                if (end_dt - timestamp_dt) != timedelta(hours=1):
                    continue

                if end_dt > now or value < 0:
                    continue

                timestamp = timestamp_dt.isoformat()

                # Loại trùng timestamp trong dữ liệu API.
                valid[timestamp] = (
                    sensor_id,
                    timestamp,
                    value,
                    parameter.get("units"),
                    now.isoformat(),
                    "OpenAQ"
                )

            rows = sorted(valid.values(), key=lambda x: x[1])

            print("Bản ghi hourly hợp lệ:", len(rows))

            if rows:
                print("Bản ghi đầu:", rows[0][1], rows[0][2])
                print("Bản ghi cuối:", rows[-1][1], rows[-1][2])

            total_candidates += len(rows)

            if apply_mode and rows:
                before = conn.total_changes

                conn.executemany("""
                    INSERT OR IGNORE INTO pm25_hourly
                    (sensor_id, datetime_utc, pm25_mean,
                     unit, fetched_at, source)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, rows)

                inserted = conn.total_changes - before
                total_inserted += inserted

                print("Số bản ghi mới được thêm:", inserted)

        if apply_mode:
            conn.commit()
            print("\nĐÃ CẬP NHẬT SQLITE.")
            print("Tổng bản ghi hợp lệ:", total_candidates)
            print("Tổng bản ghi mới thêm:", total_inserted)
        else:
            print("\nCHẾ ĐỘ DRY-RUN: CHƯA GHI DATABASE.")
            print("Tổng bản ghi hourly hợp lệ:", total_candidates)
            print("Muốn ghi dữ liệu, chạy thêm tham số --apply.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
