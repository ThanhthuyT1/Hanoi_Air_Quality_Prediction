"""Phan tich kham pha du lieu PM2.5 lich su cho du an Hanoi Air Quality.

Nguon mac dinh: data/processed/hanoi_pm25_historical_hourly.csv
Khong doc SQLite live va khong dong bo du lieu VPS.
Ket qua: data/processed/analysis/historical_eda/
"""
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

ROOT_DIR = Path(__file__).resolve().parent.parent
INPUT_FILE = ROOT_DIR / "data" / "processed" / "hanoi_pm25_historical_hourly.csv"
OUTPUT_DIR = ROOT_DIR / "data" / "processed" / "analysis" / "historical_eda"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

sns.set_theme(style="whitegrid")
plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.unicode_minus"] = False


def load_data():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Khong tim thay file du lieu lich su: {INPUT_FILE}")
    df = pd.read_csv(INPUT_FILE)
    required = {"datetime_utc", "pm25_mean", "station_name", "sensor_id", "coverage_percent"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Thieu cot bat buoc trong du lieu: {', '.join(sorted(missing))}")

    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True, errors="coerce")
    if "datetime_local" in df.columns:
        df["datetime_local"] = pd.to_datetime(df["datetime_local"], utc=True, errors="coerce")
        # File hien tai luu datetime_local co timezone +07:00; parse utc=True roi chuyen lai HN.
        df["datetime_local"] = df["datetime_local"].dt.tz_convert("Asia/Ho_Chi_Minh")
    else:
        df["datetime_local"] = df["datetime_utc"].dt.tz_convert("Asia/Ho_Chi_Minh")
    df["pm25_mean"] = pd.to_numeric(df["pm25_mean"], errors="coerce")
    df["coverage_percent"] = pd.to_numeric(df["coverage_percent"], errors="coerce")
    df["sensor_id"] = pd.to_numeric(df["sensor_id"], errors="coerce")
    df = df.dropna(subset=["datetime_utc", "station_name", "sensor_id"]).copy()
    df["sensor_id"] = df["sensor_id"].astype(int)
    return df.sort_values(["sensor_id", "datetime_utc"]).reset_index(drop=True)


def save_csv(df, filename):
    df.to_csv(OUTPUT_DIR / filename, index=False, encoding="utf-8-sig")


def quality_audit(df):
    valid = df["pm25_mean"].dropna()
    duplicate_count = int(df.duplicated(["sensor_id", "datetime_utc"]).sum())
    rows = [
        ("total_hourly_rows", len(df), "Tong so khung gio trong file"),
        ("valid_pm25_rows", int(df["pm25_mean"].notna().sum()), "So khung gio co gia tri PM2.5"),
        ("missing_pm25_rows", int(df["pm25_mean"].isna().sum()), "Khung gio khong co gia tri PM2.5; khong tu dien gia tri"),
        ("zero_pm25_rows", int((valid == 0).sum()), "So gia tri PM2.5 bang 0"),
        ("negative_pm25_rows", int((valid < 0).sum()), "So gia tri PM2.5 am"),
        ("duplicate_station_hour_rows", duplicate_count, "Trung lap theo sensor_id va datetime_utc"),
        ("station_count", int(df["sensor_id"].nunique()), "So tram/sensor"),
        ("start_time_local", str(df["datetime_local"].min()), "Thoi diem bat dau theo gio Ha Noi"),
        ("end_time_local", str(df["datetime_local"].max()), "Thoi diem ket thuc theo gio Ha Noi"),
    ]
    save_csv(pd.DataFrame(rows, columns=["metric", "value", "description"]), "eda_data_quality_summary.csv")


def descriptive_statistics(df):
    valid = df.dropna(subset=["pm25_mean"]).copy()
    stats = valid.groupby("station_name")["pm25_mean"].agg(
        count="count", mean="mean", median="median", std="std",
        min="min", q1=lambda x: x.quantile(.25), q3=lambda x: x.quantile(.75),
        max="max"
    ).reset_index()
    stats["coefficient_of_variation_percent"] = stats["std"] / stats["mean"] * 100
    save_csv(stats.round(2), "eda_station_descriptive_statistics.csv")

    daily = valid.groupby(["station_name", valid["datetime_local"].dt.date])["pm25_mean"].agg(
        daily_mean="mean", daily_max="max", hourly_records="count"
    ).reset_index(names=["station_name", "date"])
    daily["date"] = daily["date"].astype(str)
    save_csv(daily.round(2), "eda_daily_statistics.csv")

    hourly = valid.assign(hour=valid["datetime_local"].dt.hour).groupby(
        ["station_name", "hour"]
    )["pm25_mean"].agg(mean="mean", median="median", count="count").reset_index()
    save_csv(hourly.round(2), "eda_hourly_pattern.csv")

    coverage = df.groupby("station_name").agg(
        total_hour_slots=("datetime_utc", "size"),
        observed_pm25_hours=("pm25_mean", "count"),
        missing_pm25_hours=("pm25_mean", lambda x: int(x.isna().sum())),
        average_coverage_percent=("coverage_percent", "mean")
    ).reset_index()
    coverage["pm25_observation_rate_percent"] = (
        coverage["observed_pm25_hours"] / coverage["total_hour_slots"] * 100
    )
    save_csv(coverage.round(2), "eda_station_coverage.csv")

    # IQR flags are descriptive only; rows are not removed from the analysis.
    outliers = []
    for station, group in valid.groupby("station_name"):
        q1, q3 = group["pm25_mean"].quantile([.25, .75])
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        mask = (group["pm25_mean"] < lower) | (group["pm25_mean"] > upper)
        outliers.append({"station_name": station, "q1": q1, "q3": q3,
                         "iqr": iqr, "lower_bound": lower, "upper_bound": upper,
                         "outlier_count": int(mask.sum()),
                         "outlier_percent": mask.mean() * 100})
    save_csv(pd.DataFrame(outliers).round(2), "eda_iqr_outliers.csv")
    return valid, daily, hourly


def plot_time_series(valid):
    fig, ax = plt.subplots(figsize=(14, 6))
    for station, group in valid.groupby("station_name"):
        group = group.sort_values("datetime_local")
        ax.plot(group["datetime_local"], group["pm25_mean"], label=station, linewidth=1.15)
    ax.set(title="Dien bien PM2.5 theo thoi gian - du lieu lich su",
           xlabel="Thoi gian (Ha Noi)", ylabel="PM2.5 (µg/m³)")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_historical_time_series.png", dpi=220)
    plt.close(fig)


def plot_station_comparison(valid):
    fig, ax = plt.subplots(figsize=(10, 6))
    means = valid.groupby("station_name", as_index=False)["pm25_mean"].mean()
    means = means.sort_values("pm25_mean", ascending=False)
    ax.bar(means["station_name"], means["pm25_mean"])
    ax.set(title="So sanh PM2.5 trung binh giua cac tram",
           xlabel="Tram quan trac", ylabel="PM2.5 trung binh (µg/m³)")
    ax.tick_params(axis="x", rotation=12)
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_station_mean_comparison.png", dpi=220)
    plt.close(fig)


def plot_distribution(valid):
    fig, ax = plt.subplots(figsize=(11, 6))
    sns.histplot(data=valid, x="pm25_mean", hue="station_name", bins=30,
                 element="step", stat="density", common_norm=False, ax=ax)
    ax.set(title="Phan bo nong do PM2.5 theo tram", xlabel="PM2.5 (µg/m³)", ylabel="Mat do")
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_pm25_distribution.png", dpi=220)
    plt.close(fig)


def plot_boxplot(valid):
    fig, ax = plt.subplots(figsize=(10, 6))
    sns.boxplot(data=valid, x="station_name", y="pm25_mean", ax=ax)
    ax.set(title="Boxplot PM2.5 va cac gia tri ngoai le theo tram",
           xlabel="Tram quan trac", ylabel="PM2.5 (µg/m³)")
    ax.tick_params(axis="x", rotation=12)
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_pm25_boxplot.png", dpi=220)
    plt.close(fig)


def plot_hourly_pattern(hourly):
    fig, ax = plt.subplots(figsize=(12, 6))
    sns.lineplot(data=hourly, x="hour", y="mean", hue="station_name", marker="o", ax=ax)
    ax.set(title="Mau bien dong PM2.5 trung binh theo gio trong ngay",
           xlabel="Gio trong ngay (gio Ha Noi)", ylabel="PM2.5 trung binh (µg/m³)")
    ax.set_xticks(range(24))
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_hourly_pattern.png", dpi=220)
    plt.close(fig)


def plot_daily_trend(daily):
    fig, ax = plt.subplots(figsize=(14, 6))
    sns.lineplot(data=daily, x="date", y="daily_mean", hue="station_name", marker="o", ax=ax)
    ax.set(title="PM2.5 trung binh theo ngay", xlabel="Ngay (Ha Noi)", ylabel="PM2.5 trung binh (µg/m³)")
    ax.tick_params(axis="x", rotation=45)
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_daily_trend.png", dpi=220)
    plt.close(fig)


def plot_coverage(df):
    pivot = df.assign(date=df["datetime_local"].dt.strftime("%Y-%m-%d"))
    pivot = pivot.pivot_table(index="station_name", columns="date", values="pm25_mean", aggfunc="count")
    fig, ax = plt.subplots(figsize=(15, 4))
    sns.heatmap(pivot, cmap="YlGnBu", linewidths=.15, cbar_kws={"label": "So gio co du lieu"}, ax=ax)
    ax.set(title="Ban do do phu du lieu theo tram va ngay", xlabel="Ngay", ylabel="Tram quan trac")
    ax.tick_params(axis="x", rotation=45)
    fig.tight_layout()
    fig.savefig(OUTPUT_DIR / "eda_data_coverage_heatmap.png", dpi=220)
    plt.close(fig)


def main():
    print("=== PHAN TICH KHAM PHA DU LIEU PM2.5 LICH SU ===")
    print(f"Nguon: {INPUT_FILE}")
    df = load_data()
    print(f"So khung gio: {len(df)} | So tram: {df['sensor_id'].nunique()}")
    print(f"Khoang thoi gian: {df['datetime_local'].min()} -> {df['datetime_local'].max()}")
    quality_audit(df)
    valid, daily, hourly = descriptive_statistics(df)
    plot_time_series(valid)
    plot_station_comparison(valid)
    plot_distribution(valid)
    plot_boxplot(valid)
    plot_hourly_pattern(hourly)
    plot_daily_trend(daily)
    plot_coverage(df)
    print(f"Hoan thanh. Ket qua luu tai: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()
