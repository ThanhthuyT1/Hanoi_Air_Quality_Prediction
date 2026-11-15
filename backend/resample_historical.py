
from pathlib import Path
import pandas as pd


# ==================================================
# 1. CẤU HÌNH
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    ROOT_DIR / "data" / "processed"
    / "hanoi_pm25_history_checked.csv"
)

OUTPUT_DIR = ROOT_DIR / "data" / "processed"

OUTPUT_FILE = OUTPUT_DIR / "hanoi_pm25_historical_hourly.csv"

REPORT_FILE = OUTPUT_DIR / "historical_hourly_completeness.csv"


# Số phép đo kỳ vọng trong một giờ
EXPECTED_MEASUREMENTS = {
    13502151: 12,
    13502154: 12,
    14581375: 1
}


# ==================================================
# 2. ĐỌC DỮ LIỆU
# ==================================================

def load_data():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file: {INPUT_FILE}"
        )

    df = pd.read_csv(INPUT_FILE)

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
        utc=True,
        errors="coerce"
    )

    df["pm25"] = pd.to_numeric(
        df["pm25"],
        errors="coerce"
    )

    df["sensor_id"] = pd.to_numeric(
        df["sensor_id"],
        errors="coerce"
    )

    df = df.dropna(
        subset=[
            "datetime_utc",
            "pm25",
            "sensor_id"
        ]
    )

    df["sensor_id"] = df["sensor_id"].astype(int)

    df = df[df["pm25"] >= 0]

    return df


# ==================================================
# 3. TỔNG HỢP THEO GIỜ
# ==================================================

def resample_hourly(df):

    results = []

    for sensor_id, group in df.groupby("sensor_id"):

        group = group.sort_values("datetime_utc")

        station_name = group["station_name"].iloc[0]
        location_id = group["location_id"].iloc[0]
        units = group["units"].iloc[0]

        expected = EXPECTED_MEASUREMENTS.get(sensor_id)

        if expected is None:
            print(f"Bỏ qua sensor chưa cấu hình: {sensor_id}")
            continue

        group = group.set_index("datetime_utc")

        hourly = group["pm25"].resample("1h").agg(
            pm25_mean="mean",
            measurement_count="count",
            pm25_min="min",
            pm25_max="max",
            pm25_std="std"
        )

        # Tạo đầy đủ các mốc giờ giữa đầu và cuối dữ liệu
        full_index = pd.date_range(
            start=group.index.min().floor("h"),
            end=group.index.max().floor("h"),
            freq="1h"
        )

        hourly = hourly.reindex(full_index)
        hourly.index.name = "datetime_utc"

        hourly = hourly.reset_index()

        hourly["location_id"] = location_id
        hourly["station_name"] = station_name
        hourly["sensor_id"] = sensor_id
        hourly["units"] = units

        hourly["measurement_count"] = (
            hourly["measurement_count"].fillna(0).astype(int)
        )

        hourly["expected_measurements"] = expected

        hourly["coverage_percent"] = (
            hourly["measurement_count"] / expected * 100
        ).clip(upper=100).round(2)

        hourly["data_status"] = "Missing"

        hourly.loc[
            hourly["coverage_percent"] >= 80,
            "data_status"
        ] = "Good"

        hourly.loc[
            (hourly["coverage_percent"] > 0)
            & (hourly["coverage_percent"] < 80),
            "data_status"
        ] = "Incomplete"

        # Chuyển sang giờ Việt Nam
        hourly["datetime_local"] = (
            hourly["datetime_utc"]
            .dt.tz_convert("Asia/Ho_Chi_Minh")
        )

        results.append(hourly)

    if not results:
        raise ValueError("Không có dữ liệu sensor hợp lệ.")

    return pd.concat(results, ignore_index=True)


# ==================================================
# 4. BÁO CÁO ĐỘ ĐẦY ĐỦ
# ==================================================

def create_report(hourly):

    report = (
        hourly.groupby(
            ["location_id", "station_name", "sensor_id"]
        )
        .agg(
            total_hours=("datetime_utc", "count"),

            observed_hours=(
                "measurement_count",
                lambda x: (x > 0).sum()
            ),

            missing_hours=(
                "measurement_count",
                lambda x: (x == 0).sum()
            ),

            good_hours=(
                "data_status",
                lambda x: (x == "Good").sum()
            ),

            incomplete_hours=(
                "data_status",
                lambda x: (x == "Incomplete").sum()
            ),

            average_coverage=("coverage_percent", "mean")
        )
        .reset_index()
    )

    report["average_coverage"] = (
        report["average_coverage"].round(2)
    )

    return report


# ==================================================
# 5. CHƯƠNG TRÌNH CHÍNH
# ==================================================

def main():

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("ĐANG ĐỌC DỮ LIỆU LỊCH SỬ...")

    df = load_data()

    print("Tổng bản ghi:", len(df))
    print("Số sensor:", df["sensor_id"].nunique())

    print("\nĐANG CHUẨN HÓA THEO GIỜ...")

    hourly = resample_hourly(df)

    print("\nĐANG TẠO BÁO CÁO...")

    report = create_report(hourly)

    # Lưu dữ liệu
    hourly.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    report.to_csv(
        REPORT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    print("\n========== KẾT QUẢ ==========")

    print("Tổng số dòng theo giờ:", len(hourly))

    print(
        "Số trạm:",
        hourly["sensor_id"].nunique()
    )

    print("\nBÁO CÁO ĐỘ ĐẦY ĐỦ:")

    print(report.to_string(index=False))

    print("\n15 DÒNG DỮ LIỆU ĐẦU:")

    print(
        hourly[
            [
                "station_name",
                "datetime_local",
                "pm25_mean",
                "measurement_count",
                "coverage_percent",
                "data_status"
            ]
        ].head(15).to_string(index=False)
    )

    print("\nĐÃ LƯU FILE:")
    print(OUTPUT_FILE)
    print(REPORT_FILE)


if __name__ == "__main__":
    main()
