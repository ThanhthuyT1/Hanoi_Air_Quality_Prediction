
from pathlib import Path
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = ROOT_DIR / "data" / "raw" / "hanoi_pm25_history.csv"

OUTPUT_DIR = ROOT_DIR / "data" / "processed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "hanoi_pm25_history_checked.csv"
INTERVAL_FILE = OUTPUT_DIR / "historical_interval_report.csv"
STATS_FILE = OUTPUT_DIR / "historical_station_statistics.csv"
OUTLIER_FILE = OUTPUT_DIR / "historical_outlier_report.csv"


def main():
    print("ĐANG KIỂM TRA CHẤT LƯỢNG DỮ LIỆU LỊCH SỬ")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Không tìm thấy: {INPUT_FILE}")

    df = pd.read_csv(INPUT_FILE)

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"], utc=True, errors="coerce"
    )

    df["pm25"] = pd.to_numeric(
        df["pm25"], errors="coerce"
    )

    print("\n1. TỔNG QUAN")
    print("Số bản ghi:", len(df))
    print("Số sensor:", df["sensor_id"].nunique())
    print("Thời gian bắt đầu:", df["datetime_utc"].min())
    print("Thời gian kết thúc:", df["datetime_utc"].max())

    print("\n2. GIÁ TRỊ THIẾU")
    print(df.isnull().sum().to_string())

    print("\n3. BẢN GHI TRÙNG")
    duplicate_count = df.duplicated(
        subset=["sensor_id", "datetime_utc"]
    ).sum()
    print("Số bản ghi trùng:", duplicate_count)

    print("\n4. GIÁ TRỊ PM2.5")
    print("Giá trị âm:", (df["pm25"] < 0).sum())
    print("Giá trị bằng 0:", (df["pm25"] == 0).sum())

    # Loại bỏ bản ghi không hợp lệ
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

    # Kiểm tra khoảng cách thời gian giữa các phép đo
    interval_reports = []

    for sensor_id, group in df.groupby("sensor_id"):
        group = group.sort_values("datetime_utc")

        intervals = (
            group["datetime_utc"]
            .diff()
            .dt.total_seconds()
            .div(60)
            .dropna()
        )

        interval_reports.append({
            "sensor_id": sensor_id,
            "station_name": group["station_name"].iloc[0],
            "record_count": len(group),
            "median_interval_minutes": intervals.median(),
            "mean_interval_minutes": intervals.mean(),
            "max_gap_minutes": intervals.max(),
            "min_interval_minutes": intervals.min()
        })

    interval_df = pd.DataFrame(interval_reports)

    # Thống kê theo trạm
    stats = (
        df.groupby("station_name")["pm25"]
        .agg(
            count="count",
            mean="mean",
            median="median",
            min="min",
            max="max",
            std="std"
        )
        .round(2)
        .reset_index()
    )

    # Phát hiện ngoại lệ bằng IQR, chỉ đánh dấu, không xóa
    outlier_reports = []

    for station, group in df.groupby("station_name"):
        q1 = group["pm25"].quantile(0.25)
        q3 = group["pm25"].quantile(0.75)
        iqr = q3 - q1

        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr

        outliers = group[
            (group["pm25"] < lower)
            | (group["pm25"] > upper)
        ]

        outlier_reports.append({
            "station_name": station,
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "lower_bound": round(lower, 2),
            "upper_bound": round(upper, 2),
            "outlier_count": len(outliers),
            "outlier_percent": round(
                len(outliers) / len(group) * 100, 2
            )
        })

    outlier_df = pd.DataFrame(outlier_reports)

    # Lưu kết quả
    df.to_csv(
        OUTPUT_FILE, index=False, encoding="utf-8-sig"
    )

    interval_df.to_csv(
        INTERVAL_FILE, index=False, encoding="utf-8-sig"
    )

    stats.to_csv(
        STATS_FILE, index=False, encoding="utf-8-sig"
    )

    outlier_df.to_csv(
        OUTLIER_FILE, index=False, encoding="utf-8-sig"
    )

    print("\n5. KHOẢNG CÁCH GIỮA CÁC PHÉP ĐO")
    print(interval_df.round(2).to_string(index=False))

    print("\n6. THỐNG KÊ THEO TRẠM")
    print(stats.to_string(index=False))

    print("\n7. PHÁT HIỆN NGOẠI LỆ IQR")
    print(outlier_df.to_string(index=False))

    print("\nĐÃ LƯU CÁC FILE:")
    print(OUTPUT_FILE)
    print(INTERVAL_FILE)
    print(STATS_FILE)
    print(OUTLIER_FILE)


if __name__ == "__main__":
    main()
