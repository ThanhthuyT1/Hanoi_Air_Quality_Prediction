
from pathlib import Path

import pandas as pd


# ==================================================
# 1. CẤU HÌNH ĐƯỜNG DẪN
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = ROOT_DIR / "data" / "processed" / "hanoi_pm25_checked.csv"
OUTPUT_DIR = ROOT_DIR / "data" / "processed"

OUTPUT_FILE = OUTPUT_DIR / "hanoi_pm25_hourly.csv"
COMPLETENESS_FILE = OUTPUT_DIR / "hourly_completeness_report.csv"


# Số phép đo kỳ vọng trong một giờ của từng sensor
# Hai trạm đầu có chu kỳ khoảng 5 phút; Dragon khoảng 60 phút.
EXPECTED_MEASUREMENTS = {
    13502151: 12,
    13502154: 12,
    14581375: 1
}


# ==================================================
# 2. ĐỌC VÀ KIỂM TRA DỮ LIỆU
# ==================================================

def load_data():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file dữ liệu: {INPUT_FILE}\n"
            "Hãy chạy check_data_quality.py trước."
        )

    df = pd.read_csv(INPUT_FILE)

    required_columns = [
        "location_id",
        "station_name",
        "sensor_id",
        "datetime_utc",
        "pm25",
        "units"
    ]

    missing_columns = [
        col for col in required_columns if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"File thiếu các cột: {missing_columns}"
        )

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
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

    df["sensor_id"] = df["sensor_id"].astype(int)

    return df


# ==================================================
# 3. CHUYỂN DỮ LIỆU THÀNH TRUNG BÌNH THEO GIỜ
# ==================================================

def resample_by_hour(df):
    hourly_results = []

    for sensor_id, group in df.groupby("sensor_id"):

        group = group.sort_values("datetime_utc").copy()

        station_name = group["station_name"].iloc[0]
        location_id = group["location_id"].iloc[0]
        units = group["units"].iloc[0]

        expected = EXPECTED_MEASUREMENTS.get(sensor_id)

        if expected is None:
            print(
                f"Bỏ qua sensor {sensor_id}: "
                "chưa khai báo tần suất đo kỳ vọng."
            )
            continue

        # Đặt thời gian làm index
        group = group.set_index("datetime_utc")

        # Gộp các phép đo thành từng giờ
        hourly = group["pm25"].resample(
            "1h",
            label="left",
            closed="left"
        ).agg(
            pm25_mean="mean",
            measurement_count="count",
            pm25_min="min",
            pm25_max="max"
        )

        # Bảo đảm có đủ các mốc giờ từ đầu đến cuối dữ liệu
        full_index = pd.date_range(
            start=group.index.min().floor("h"),
            end=group.index.max().floor("h"),
            freq="1h"
        )

        hourly = hourly.reindex(full_index)

        hourly.index.name = "datetime_utc"

        hourly = hourly.reset_index()

        # Bổ sung thông tin trạm
        hourly["location_id"] = location_id
        hourly["station_name"] = station_name
        hourly["sensor_id"] = sensor_id
        hourly["units"] = units

        # Tính mức độ đầy đủ của dữ liệu
        hourly["expected_measurements"] = expected

        hourly["coverage_percent"] = (
            hourly["measurement_count"].fillna(0)
            / expected * 100
        ).clip(upper=100)

        # Phân loại mức độ đầy đủ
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

        hourly_results.append(hourly)

    if not hourly_results:
        raise ValueError("Không có sensor nào được xử lý.")

    result = pd.concat(
        hourly_results,
        ignore_index=True
    )

    # Chuyển sang giờ Việt Nam để tiện đọc
    result["datetime_local"] = (
        result["datetime_utc"]
        .dt.tz_convert("Asia/Ho_Chi_Minh")
    )

    result = result.sort_values(
        ["sensor_id", "datetime_utc"]
    )

    return result


# ==================================================
# 4. TẠO BÁO CÁO ĐỘ ĐẦY ĐỦ DỮ LIỆU
# ==================================================

def create_completeness_report(hourly):
    report = (
        hourly.groupby(
            ["location_id", "station_name", "sensor_id"]
        )
        .agg(
            total_hours=("datetime_utc", "count"),
            observed_hours=("measurement_count",
                            lambda x: (x > 0).sum()),
            missing_hours=("measurement_count",
                           lambda x: (x == 0).sum()),
            good_hours=("data_status",
                        lambda x: (x == "Good").sum()),
            incomplete_hours=("data_status",
                              lambda x: (x == "Incomplete").sum()),
            average_coverage=("coverage_percent", "mean")
        )
        .reset_index()
    )

    report["average_coverage"] = (
        report["average_coverage"].round(2)
    )

    return report


# ==================================================
# 5. CHẠY CHƯƠNG TRÌNH
# ==================================================

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Đang đọc dữ liệu...")
    df = load_data()

    print(f"Tổng số bản ghi ban đầu: {len(df)}")

    print("\nĐang chuyển dữ liệu sang chu kỳ 1 giờ...")
    hourly = resample_by_hour(df)

    print("\nĐang tạo báo cáo độ đầy đủ...")
    report = create_completeness_report(hourly)

    # Lưu kết quả
    hourly.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    report.to_csv(
        COMPLETENESS_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    # Hiển thị kết quả
    print("\n========== KẾT QUẢ ==========")

    print(f"Số dòng dữ liệu theo giờ: {len(hourly)}")
    print(f"Số trạm: {hourly['sensor_id'].nunique()}")

    print("\nBÁO CÁO ĐỘ ĐẦY ĐỦ:")
    print(report.to_string(index=False))

    print("\nDỮ LIỆU THEO GIỜ:")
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

    print("\nĐã lưu các file:")
    print(OUTPUT_FILE)
    print(COMPLETENESS_FILE)


if __name__ == "__main__":
    main()
