
import pandas as pd
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]

input_file = ROOT_DIR / "data/raw/hanoi_sensors.csv"

df = pd.read_csv(input_file)

# Lọc sensor PM2.5
pm25_df = df[
    df["parameter_name"].str.lower().isin(["pm25", "pm2.5"])
].copy()

# Chọn các cột cần phân tích
columns = [
    "location_id",
    "station_name",
    "sensor_id",
    "parameter_name",
    "units",
    "datetime_first",
    "datetime_last"
]

pm25_df = pm25_df[columns]

print("========== PHÂN TÍCH SENSOR PM2.5 ==========")

print("Tổng số sensor PM2.5:", len(pm25_df))

print("\nĐơn vị đo:")
print(pm25_df["units"].value_counts(dropna=False))

print("\nThời điểm dữ liệu đầu tiên:")
print(pm25_df["datetime_first"].min())

print("\nThời điểm dữ liệu gần nhất:")
print(pm25_df["datetime_last"].max())

print("\nCác sensor PM2.5:")
print(pm25_df.to_string(index=False))

# Lưu kết quả riêng
output_file = ROOT_DIR / "data/raw/hanoi_pm25_sensors.csv"

pm25_df.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)

print("\nĐã lưu:", output_file)
