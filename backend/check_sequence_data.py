from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
path = ROOT / "data/processed/hanoi_pm25_training.csv"

df = pd.read_csv(path)
df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
df = df.sort_values(["station_id", "datetime_utc"])

features = [
    "pm25_mean",
    "pm25_lag_1",
    "pm25_lag_2",
    "pm25_lag_3",
    "pm25_lag_24",
    "pm25_rolling_mean_3h",
    "pm25_rolling_mean_24h",
    "hour_sin",
    "hour_cos",
    "day_sin",
    "day_cos"
]

print("TỔNG SỐ DÒNG:", len(df))
print("SỐ TRẠM:", df["station_id"].nunique())
print("\nKIỂU DỮ LIỆU:")
print(df[features].dtypes)

print("\nKIỂM TRA GIÁ TRỊ THIẾU:")
print(df[features + ["target_pm25_next_hour"]].isna().sum())

print("\nTHỐNG KÊ THEO TRẠM:")
for sid, g in df.groupby("station_id"):
    g = g.sort_values("datetime_utc")
    gaps = g["datetime_utc"].diff().dropna()
    print(f"\nTrạm {sid}")
    print("Số mẫu:", len(g))
    print("Bắt đầu:", g["datetime_utc"].min())
    print("Kết thúc:", g["datetime_utc"].max())
    print("Khoảng cách đúng 1 giờ:", int((gaps == pd.Timedelta(hours=1)).sum()))
    print("Khoảng cách khác 1 giờ:", int((gaps != pd.Timedelta(hours=1)).sum()))

print("\nKIỂM TRA NUMPY:")
print("NumPy:", np.__version__)
