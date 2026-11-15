
from pathlib import Path

import numpy as np
import pandas as pd


# ==================================================
# 1. CẤU HÌNH
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    ROOT_DIR / "data" / "processed"
    / "hanoi_pm25_historical_hourly.csv"
)

OUTPUT_DIR = ROOT_DIR / "data" / "processed"

OUTPUT_FILE = OUTPUT_DIR / "hanoi_pm25_training.csv"
REPORT_FILE = OUTPUT_DIR / "training_data_report.csv"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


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

    df["pm25_mean"] = pd.to_numeric(
        df["pm25_mean"],
        errors="coerce"
    )

    df["sensor_id"] = pd.to_numeric(
        df["sensor_id"],
        errors="coerce"
    )

    df = df.dropna(
        subset=[
            "datetime_utc",
            "pm25_mean",
            "sensor_id"
        ]
    )

    df["sensor_id"] = df["sensor_id"].astype(int)

    df = df[df["pm25_mean"] >= 0]

    df = df.sort_values(
        ["sensor_id", "datetime_utc"]
    ).reset_index(drop=True)

    # Mỗi sensor chỉ được có một dòng tại một thời điểm
    df = df.drop_duplicates(
        subset=["sensor_id", "datetime_utc"]
    )

    return df


# ==================================================
# 3. TẠO ĐẶC TRƯNG CHO TỪNG TRẠM
# ==================================================

def create_features(df):

    all_results = []

    for sensor_id, group in df.groupby("sensor_id"):

        group = group.sort_values(
            "datetime_utc"
        ).copy()

        group = group.set_index("datetime_utc")

        # Tạo chuỗi thời gian đầy đủ theo giờ.
        # Những giờ không có phép đo sẽ giữ NaN.
        full_index = pd.date_range(
            start=group.index.min(),
            end=group.index.max(),
            freq="1h"
        )

        group = group.reindex(full_index)
        group.index.name = "datetime_utc"

        group["sensor_id"] = sensor_id

        group["station_name"] = (
            group["station_name"].ffill().bfill()
        )

        # Giá trị PM2.5 quá khứ
        group["pm25_lag_1"] = group["pm25_mean"].shift(1)
        group["pm25_lag_2"] = group["pm25_mean"].shift(2)
        group["pm25_lag_3"] = group["pm25_mean"].shift(3)
        group["pm25_lag_24"] = group["pm25_mean"].shift(24)

        # Trung bình quá khứ, không sử dụng dữ liệu tương lai
        group["pm25_rolling_mean_3h"] = (
            group["pm25_mean"]
            .shift(1)
            .rolling(window=3, min_periods=3)
            .mean()
        )

        group["pm25_rolling_mean_24h"] = (
            group["pm25_mean"]
            .shift(1)
            .rolling(window=24, min_periods=24)
            .mean()
        )

        # Nhãn: PM2.5 sau đúng 1 giờ
        group["target_pm25_next_hour"] = (
            group["pm25_mean"].shift(-1)
        )

        # Chỉ giữ những mẫu có dữ liệu liên tục:
        # thời điểm hiện tại và thời điểm kế tiếp phải có PM2.5.
        group["next_datetime"] = (
            pd.Series(group.index, index=group.index)
            .shift(-1)
        )

        continuous = (
            group["next_datetime"]
            - pd.Series(group.index, index=group.index)
        ) == pd.Timedelta(hours=1)

        # Thêm đặc trưng thời gian
        group["hour"] = group.index.hour
        group["day_of_week"] = group.index.dayofweek
        group["month"] = group.index.month

        group["hour_sin"] = np.sin(
            2 * np.pi * group["hour"] / 24
        )

        group["hour_cos"] = np.cos(
            2 * np.pi * group["hour"] / 24
        )

        group["day_sin"] = np.sin(
            2 * np.pi * group["day_of_week"] / 7
        )

        group["day_cos"] = np.cos(
            2 * np.pi * group["day_of_week"] / 7
        )

        # Đưa index về cột
        group = group.reset_index()

        continuous = continuous.reset_index(drop=True)

        # Danh sách đặc trưng bắt buộc
        feature_columns = [
            "pm25_mean",
            "pm25_lag_1",
            "pm25_lag_2",
            "pm25_lag_3",
            "pm25_lag_24",
            "pm25_rolling_mean_3h",
            "pm25_rolling_mean_24h",
            "hour",
            "day_of_week",
            "month",
            "hour_sin",
            "hour_cos",
            "day_sin",
            "day_cos"
        ]

        # Chỉ giữ mẫu có đủ đặc trưng và nhãn
        valid_rows = (
            continuous
            & group["target_pm25_next_hour"].notna()
            & group[feature_columns].notna().all(axis=1)
        )

        group = group.loc[valid_rows].copy()

        group["station_id"] = sensor_id

        all_results.append(group)

    if not all_results:
        raise ValueError(
            "Không tạo được mẫu huấn luyện. "
            "Hãy kiểm tra dữ liệu đầu vào."
        )

    result = pd.concat(
        all_results,
        ignore_index=True
    )

    return result


# ==================================================
# 4. TẠO BÁO CÁO
# ==================================================

def create_report(training_data):

    report = (
        training_data.groupby(
            ["station_id", "station_name"]
        )
        .agg(
            sample_count=("target_pm25_next_hour", "count"),
            mean_target=("target_pm25_next_hour", "mean"),
            min_target=("target_pm25_next_hour", "min"),
            max_target=("target_pm25_next_hour", "max")
        )
        .round(2)
        .reset_index()
    )

    return report


# ==================================================
# 5. CHƯƠNG TRÌNH CHÍNH
# ==================================================

def main():

    print("ĐANG ĐỌC DỮ LIỆU THEO GIỜ...")

    df = load_data()

    print("Số dòng dữ liệu:", len(df))
    print("Số trạm:", df["sensor_id"].nunique())

    print("\nĐANG TẠO ĐẶC TRƯNG VÀ NHÃN...")

    training_data = create_features(df)

    print("\n========== KẾT QUẢ ==========")

    print(
        "Tổng số mẫu huấn luyện:",
        len(training_data)
    )

    print(
        "Số trạm:",
        training_data["station_id"].nunique()
    )

    print("\nSỐ MẪU THEO TRẠM:")

    report = create_report(training_data)

    print(report.to_string(index=False))

    print("\nCÁC CỘT DỮ LIỆU:")

    print(training_data.columns.tolist())

    # Lưu dữ liệu
    training_data.to_csv(
        OUTPUT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    report.to_csv(
        REPORT_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    print("\n15 MẪU ĐẦU TIÊN:")

    print(
        training_data[
            [
                "station_name",
                "datetime_utc",
                "pm25_mean",
                "pm25_lag_1",
                "pm25_lag_24",
                "target_pm25_next_hour"
            ]
        ].head(15).to_string(index=False)
    )

    print("\nĐÃ LƯU FILE:")
    print(OUTPUT_FILE)
    print(REPORT_FILE)


if __name__ == "__main__":
    main()
