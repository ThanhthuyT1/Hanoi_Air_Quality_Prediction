
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns


# ==================================================
# 1. CẤU HÌNH
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    ROOT_DIR / "data" / "processed" / "hanoi_pm25_hourly.csv"
)

OUTPUT_DIR = ROOT_DIR / "data" / "processed" / "analysis"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

sns.set_theme(style="whitegrid")

plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.unicode_minus"] = False


# ==================================================
# 2. ĐỌC DỮ LIỆU
# ==================================================

def load_data():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file: {INPUT_FILE}"
        )

    df = pd.read_csv(INPUT_FILE)

    df["datetime_local"] = pd.to_datetime(
        df["datetime_local"],
        utc=True
    ).dt.tz_convert("Asia/Ho_Chi_Minh")

    df["pm25_mean"] = pd.to_numeric(
        df["pm25_mean"],
        errors="coerce"
    )

    df = df.dropna(subset=["pm25_mean"])

    return df


# ==================================================
# 3. THỐNG KÊ MÔ TẢ
# ==================================================

def descriptive_statistics(df):
    stats = (
        df.groupby("station_name")["pm25_mean"]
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

    stats.to_csv(
        OUTPUT_DIR / "pm25_statistics.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\n========== THỐNG KÊ PM2.5 ==========")
    print(stats.to_string(index=False))


# ==================================================
# 4. BIỂU ĐỒ PM2.5 THEO THỜI GIAN
# ==================================================

def plot_time_series(df):
    plt.figure(figsize=(14, 6))

    for station, group in df.groupby("station_name"):
        group = group.sort_values("datetime_local")

        plt.plot(
            group["datetime_local"],
            group["pm25_mean"],
            label=station,
            linewidth=1.5
        )

    plt.title("Biến động nồng độ PM2.5 theo thời gian")
    plt.xlabel("Thời gian")
    plt.ylabel("PM2.5 (µg/m³)")
    plt.legend()
    plt.xticks(rotation=30)
    plt.tight_layout()

    plt.savefig(
        OUTPUT_DIR / "pm25_time_series.png",
        dpi=300
    )

    plt.close()


# ==================================================
# 5. BIỂU ĐỒ SO SÁNH GIỮA CÁC TRẠM
# ==================================================

def plot_station_comparison(df):
    plt.figure(figsize=(10, 6))

    sns.barplot(
        data=df,
        x="station_name",
        y="pm25_mean",
        errorbar=None
    )

    plt.title("Nồng độ PM2.5 trung bình theo trạm")
    plt.xlabel("Trạm quan trắc")
    plt.ylabel("PM2.5 (µg/m³)")
    plt.xticks(rotation=15)
    plt.tight_layout()

    plt.savefig(
        OUTPUT_DIR / "pm25_station_comparison.png",
        dpi=300
    )

    plt.close()


# ==================================================
# 6. BIỂU ĐỒ PHÂN BỐ PM2.5
# ==================================================

def plot_distribution(df):
    plt.figure(figsize=(10, 6))

    sns.histplot(
        data=df,
        x="pm25_mean",
        hue="station_name",
        kde=True,
        bins=30,
        element="step"
    )

    plt.title("Phân bố nồng độ PM2.5 tại các trạm")
    plt.xlabel("PM2.5 (µg/m³)")
    plt.ylabel("Tần suất")
    plt.tight_layout()

    plt.savefig(
        OUTPUT_DIR / "pm25_distribution.png",
        dpi=300
    )

    plt.close()


# ==================================================
# 7. PHÂN TÍCH THEO GIỜ TRONG NGÀY
# ==================================================

def plot_hourly_pattern(df):
    df = df.copy()

    df["hour"] = df["datetime_local"].dt.hour

    hourly_pattern = (
        df.groupby(["station_name", "hour"])["pm25_mean"]
        .mean()
        .reset_index()
    )

    hourly_pattern.to_csv(
        OUTPUT_DIR / "pm25_hourly_pattern.csv",
        index=False,
        encoding="utf-8-sig"
    )

    plt.figure(figsize=(12, 6))

    sns.lineplot(
        data=hourly_pattern,
        x="hour",
        y="pm25_mean",
        hue="station_name",
        marker="o"
    )

    plt.title("Biến động PM2.5 trung bình theo giờ trong ngày")
    plt.xlabel("Giờ trong ngày")
    plt.ylabel("PM2.5 (µg/m³)")
    plt.xticks(range(0, 24))
    plt.tight_layout()

    plt.savefig(
        OUTPUT_DIR / "pm25_hourly_pattern.png",
        dpi=300
    )

    plt.close()


# ==================================================
# 8. CHẠY TOÀN BỘ PHÂN TÍCH
# ==================================================

def main():
    print("Đang đọc dữ liệu...")
    df = load_data()

    print(f"Tổng số dòng dữ liệu: {len(df)}")
    print(f"Số trạm: {df['station_name'].nunique()}")

    descriptive_statistics(df)
    plot_time_series(df)
    plot_station_comparison(df)
    plot_distribution(df)
    plot_hourly_pattern(df)

    print("\nĐÃ HOÀN THÀNH PHÂN TÍCH!")
    print(f"Các kết quả được lưu tại: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
