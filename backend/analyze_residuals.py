
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RESULT_DIR = os.path.join(BASE_DIR, "results")
OUTPUT_DIR = os.path.join(RESULT_DIR, "residual_analysis")

os.makedirs(OUTPUT_DIR, exist_ok=True)

sns.set_theme(style="whitegrid")

# Đọc kết quả dự đoán
df = pd.read_csv(
    os.path.join(RESULT_DIR, "test_predictions.csv")
)

df["datetime_utc"] = pd.to_datetime(
    df["datetime_utc"], utc=True
)

# Chuyển sang giờ Việt Nam
df["datetime_local"] = (
    df["datetime_utc"].dt.tz_convert("Asia/Ho_Chi_Minh")
)

actual = df["target_pm25_next_hour"]
predicted = df["Linear_Regression"]

# Sai số = Thực tế - Dự đoán
df["residual"] = actual - predicted

# =====================================
# 1. RESIDUAL PLOT
# =====================================

plt.figure(figsize=(10, 6))

sns.scatterplot(
    x=predicted,
    y=df["residual"],
    hue=df["station_id"].astype(str),
    alpha=0.7
)

plt.axhline(0, linestyle="--", color="red")

plt.title("Residual Plot - Linear Regression")
plt.xlabel("Giá trị PM2.5 dự đoán (µg/m³)")
plt.ylabel("Sai số (µg/m³)")

plt.tight_layout()

plt.savefig(
    os.path.join(OUTPUT_DIR, "residual_plot.png"),
    dpi=300
)

plt.close()

# =====================================
# 2. PHÂN PHỐI SAI SỐ
# =====================================

plt.figure(figsize=(10, 6))

sns.histplot(
    df["residual"],
    kde=True,
    bins=30
)

plt.axvline(0, linestyle="--", color="red")

plt.title("Phân phối sai số - Linear Regression")
plt.xlabel("Sai số (µg/m³)")
plt.ylabel("Tần suất")

plt.tight_layout()

plt.savefig(
    os.path.join(OUTPUT_DIR, "residual_distribution.png"),
    dpi=300
)

plt.close()

# =====================================
# 3. THỐNG KÊ SAI SỐ THEO TRẠM
# =====================================

station_error = df.groupby("station_id").agg(
    MAE=("residual", lambda x: np.mean(np.abs(x))),
    Mean_Error=("residual", "mean"),
    RMSE=("residual", lambda x: np.sqrt(np.mean(x ** 2))),
    Max_Error=("residual", lambda x: np.max(np.abs(x)))
).reset_index()

station_error.to_csv(
    os.path.join(OUTPUT_DIR, "station_residual_statistics.csv"),
    index=False
)

# =====================================
# 4. HIỂN THỊ
# =====================================

print("\n===== THỐNG KÊ SAI SỐ LINEAR REGRESSION =====")
print(station_error.to_string(index=False))

print("\nSai số trung bình toàn bộ:", df["residual"].mean())
print("Sai số tuyệt đối lớn nhất:", df["residual"].abs().max())

print("\nĐã lưu biểu đồ tại:", OUTPUT_DIR)
