
import os
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RESULT_DIR = os.path.join(BASE_DIR, "results")
OUTPUT_DIR = os.path.join(RESULT_DIR, "visualizations")

os.makedirs(OUTPUT_DIR, exist_ok=True)

sns.set_theme(style="whitegrid")

# Đọc kết quả
comparison = pd.read_csv(
    os.path.join(RESULT_DIR, "model_comparison.csv")
)

station_comparison = pd.read_csv(
    os.path.join(RESULT_DIR, "station_model_comparison.csv")
)

predictions = pd.read_csv(
    os.path.join(RESULT_DIR, "test_predictions.csv")
)

# Tên mô hình hiển thị
model_names = {
    "Linear_Regression": "Linear Regression",
    "Decision_Tree": "Decision Tree",
    "Random_Forest": "Random Forest",
    "SVR": "SVR",
    "XGBoost": "XGBoost",
    "Persistence_Baseline": "Persistence Baseline"
}

comparison["Model_Display"] = comparison["Model"].map(model_names)

# ==========================================
# 1. SO SÁNH MAE, RMSE
# ==========================================

metrics_long = comparison.melt(
    id_vars="Model_Display",
    value_vars=["MAE", "RMSE"],
    var_name="Metric",
    value_name="Value"
)

plt.figure(figsize=(11, 6))

sns.barplot(
    data=metrics_long,
    x="Model_Display",
    y="Value",
    hue="Metric"
)

plt.title("So sánh MAE và RMSE giữa các mô hình")
plt.xlabel("Mô hình")
plt.ylabel("Sai số (µg/m³)")
plt.xticks(rotation=20)
plt.tight_layout()

plt.savefig(
    os.path.join(OUTPUT_DIR, "model_error_comparison.png"),
    dpi=300
)
plt.close()

# ==========================================
# 2. SO SÁNH R2
# ==========================================

plt.figure(figsize=(10, 6))

sns.barplot(
    data=comparison,
    x="Model_Display",
    y="R2"
)

plt.title("So sánh hệ số R² giữa các mô hình")
plt.xlabel("Mô hình")
plt.ylabel("R²")
plt.xticks(rotation=20)
plt.tight_layout()

plt.savefig(
    os.path.join(OUTPUT_DIR, "model_r2_comparison.png"),
    dpi=300
)
plt.close()

# ==========================================
# 3. THỰC TẾ VÀ DỰ ĐOÁN
# ==========================================

prediction_columns = [
    col for col in predictions.columns
    if col in model_names
]

# Sắp xếp theo thời gian và trạm
predictions["datetime_utc"] = pd.to_datetime(
    predictions["datetime_utc"],
    utc=True
)

for station_id in predictions["station_id"].unique():

    station_data = predictions[
        predictions["station_id"] == station_id
    ].sort_values("datetime_utc")

    plt.figure(figsize=(14, 6))

    plt.plot(
        station_data["datetime_utc"],
        station_data["target_pm25_next_hour"],
        label="Giá trị thực tế",
        linewidth=2
    )

    for model in prediction_columns:
        plt.plot(
            station_data["datetime_utc"],
            station_data[model],
            label=model_names[model],
            alpha=0.8
        )

    plt.title(
        f"PM2.5 thực tế và dự đoán - Trạm {station_id}"
    )

    plt.xlabel("Thời gian (UTC)")
    plt.ylabel("PM2.5 (µg/m³)")
    plt.legend()
    plt.xticks(rotation=30)
    plt.tight_layout()

    plt.savefig(
        os.path.join(
            OUTPUT_DIR,
            f"actual_vs_predicted_{station_id}.png"
        ),
        dpi=300
    )

    plt.close()

# ==========================================
# 4. SO SÁNH MAE THEO TỪNG TRẠM
# ==========================================

station_data = station_comparison.copy()

station_data["Model_Display"] = (
    station_data["Model"].map(model_names)
)

plt.figure(figsize=(12, 6))

sns.barplot(
    data=station_data,
    x="station_id",
    y="MAE",
    hue="Model_Display"
)

plt.title("So sánh MAE của các mô hình theo từng trạm")
plt.xlabel("Mã trạm")
plt.ylabel("MAE (µg/m³)")
plt.tight_layout()

plt.savefig(
    os.path.join(OUTPUT_DIR, "station_mae_comparison.png"),
    dpi=300
)

plt.close()

print("Đã tạo xong các biểu đồ!")
print("Thư mục lưu:", OUTPUT_DIR)
