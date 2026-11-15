
import pandas as pd
import numpy as np

from pathlib import Path


# ==========================================
# 1. CẤU HÌNH
# ==========================================

ROOT_DIR = Path(__file__).resolve().parents[1]

INPUT_FILE = ROOT_DIR / "data/raw/hanoi_pm25_recent.csv"

OUTPUT_DIR = ROOT_DIR / "data/processed"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ==========================================
# 2. ĐỌC DỮ LIỆU
# ==========================================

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

    return df


# ==========================================
# 3. KIỂM TRA DỮ LIỆU THIẾU
# ==========================================

def check_missing(df):

    print("\n========== 1. DỮ LIỆU THIẾU ==========")

    missing = df.isnull().sum()

    print(missing)

    return missing


# ==========================================
# 4. KIỂM TRA BẢN GHI TRÙNG
# ==========================================

def check_duplicates(df):

    print("\n========== 2. BẢN GHI TRÙNG ==========")

    duplicate_count = df.duplicated(
        subset=["sensor_id", "datetime_utc"]
    ).sum()

    print("Số bản ghi trùng:", duplicate_count)

    return duplicate_count


# ==========================================
# 5. KIỂM TRA GIÁ TRỊ PM2.5
# ==========================================

def check_pm25(df):

    print("\n========== 3. KIỂM TRA PM2.5 ==========")

    negative = (df["pm25"] < 0).sum()

    zero = (df["pm25"] == 0).sum()

    missing = df["pm25"].isna().sum()

    print("Giá trị âm:", negative)
    print("Giá trị bằng 0:", zero)
    print("Giá trị thiếu:", missing)

    print("\nThống kê tổng thể:")

    print(
        df["pm25"].describe().round(2)
    )


# ==========================================
# 6. KIỂM TRA KHOẢNG CÁCH THỜI GIAN
# ==========================================

def check_time_intervals(df):

    print("\n========== 4. KHOẢNG CÁCH THỜI GIAN ==========")

    reports = []

    for sensor_id, group in df.groupby("sensor_id"):

        group = group.sort_values("datetime_utc")

        intervals = (
            group["datetime_utc"]
            .diff()
            .dt.total_seconds()
            .div(60)
            .dropna()
        )

        report = {
            "sensor_id": sensor_id,
            "station_name": group["station_name"].iloc[0],
            "record_count": len(group),
            "median_interval_minutes": intervals.median(),
            "mean_interval_minutes": intervals.mean(),
            "max_gap_minutes": intervals.max(),
            "min_gap_minutes": intervals.min()
        }

        reports.append(report)

    result = pd.DataFrame(reports)

    print(result.round(2).to_string(index=False))

    return result


# ==========================================
# 7. PHÁT HIỆN NGOẠI LỆ BẰNG IQR
# ==========================================

def check_outliers(df):

    print("\n========== 5. KIỂM TRA NGOẠI LỆ IQR ==========")

    reports = []

    for sensor_id, group in df.groupby("sensor_id"):

        values = group["pm25"].dropna()

        if len(values) < 4:
            continue

        q1 = values.quantile(0.25)
        q3 = values.quantile(0.75)

        iqr = q3 - q1

        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr

        outliers = values[
            (values < lower) | (values > upper)
        ]

        reports.append({
            "sensor_id": sensor_id,
            "station_name": group["station_name"].iloc[0],
            "q1": q1,
            "q3": q3,
            "lower_bound": lower,
            "upper_bound": upper,
            "outlier_count": len(outliers),
            "outlier_percent": len(outliers) / len(values) * 100
        })

    result = pd.DataFrame(reports)

    print(result.round(2).to_string(index=False))

    return result


# ==========================================
# 8. THỐNG KÊ THEO TRẠM
# ==========================================

def station_statistics(df):

    print("\n========== 6. THỐNG KÊ THEO TRẠM ==========")

    result = df.groupby(
        ["location_id", "station_name", "sensor_id"]
    )["pm25"].agg([
        "count",
        "min",
        "max",
        "mean",
        "median",
        "std"
    ]).reset_index()

    print(result.round(2).to_string(index=False))

    return result


# ==========================================
# 9. LƯU BÁO CÁO
# ==========================================

def save_reports(
    df,
    time_report,
    outlier_report,
    station_report
):

    df.to_csv(
        OUTPUT_DIR / "hanoi_pm25_checked.csv",
        index=False,
        encoding="utf-8-sig"
    )

    time_report.to_csv(
        OUTPUT_DIR / "time_interval_report.csv",
        index=False,
        encoding="utf-8-sig"
    )

    outlier_report.to_csv(
        OUTPUT_DIR / "outlier_report.csv",
        index=False,
        encoding="utf-8-sig"
    )

    station_report.to_csv(
        OUTPUT_DIR / "station_statistics.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nĐã lưu các báo cáo vào:", OUTPUT_DIR)


# ==========================================
# 10. CHƯƠNG TRÌNH CHÍNH
# ==========================================

def main():

    print("=" * 60)
    print("KIỂM TRA CHẤT LƯỢNG DỮ LIỆU PM2.5")
    print("=" * 60)

    df = load_data()

    print("\nTổng số bản ghi:", len(df))

    print(
        "Số sensor:",
        df["sensor_id"].nunique()
    )

    print(
        "Thời gian:",
        df["datetime_utc"].min(),
        "đến",
        df["datetime_utc"].max()
    )

    check_missing(df)

    check_duplicates(df)

    check_pm25(df)

    time_report = check_time_intervals(df)

    outlier_report = check_outliers(df)

    station_report = station_statistics(df)

    save_reports(
        df,
        time_report,
        outlier_report,
        station_report
    )

    print("\n" + "=" * 60)
    print("HOÀN THÀNH KIỂM TRA CHẤT LƯỢNG DỮ LIỆU")
    print("=" * 60)


if __name__ == "__main__":
    main()
