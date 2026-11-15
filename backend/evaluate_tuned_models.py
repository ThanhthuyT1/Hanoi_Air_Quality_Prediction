
import os
import joblib
import numpy as np
import pandas as pd

from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

# ==========================================
# 1. ĐƯỜNG DẪN
# ==========================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

TEST_PATH = os.path.join(
    BASE_DIR, "data", "processed", "split", "test.csv"
)

MODEL_DIR = os.path.join(BASE_DIR, "models")
RESULT_DIR = os.path.join(BASE_DIR, "results")

os.makedirs(RESULT_DIR, exist_ok=True)

# ==========================================
# 2. ĐỌC TẬP TEST
# ==========================================

df = pd.read_csv(TEST_PATH)

df["station_id"] = df["station_id"].astype(str)

TARGET = "target_pm25_next_hour"

NUMERIC_FEATURES = [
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

FEATURES = NUMERIC_FEATURES + ["station_id"]

X_test = df[FEATURES].copy()
y_test = df[TARGET]

print("Số mẫu kiểm tra:", len(df))

# ==========================================
# 3. TẢI MÔ HÌNH ĐÃ TỐI ƯU
# ==========================================

model_files = {
    "Linear_Regression_Tuned":
        "Linear_Regression_tuned.joblib",

    "XGBoost_Tuned":
        "XGBoost_tuned.joblib"
}

results = []

predictions = df[
    ["station_id", "datetime_utc", TARGET]
].copy()

# ==========================================
# 4. ĐÁNH GIÁ MÔ HÌNH
# ==========================================

for model_name, filename in model_files.items():

    model_path = os.path.join(MODEL_DIR, filename)

    if not os.path.exists(model_path):
        raise FileNotFoundError(
            f"Không tìm thấy mô hình: {model_path}"
        )

    model = joblib.load(model_path)

    y_pred = model.predict(X_test)

    mae = mean_absolute_error(y_test, y_pred)

    rmse = np.sqrt(
        mean_squared_error(y_test, y_pred)
    )

    r2 = r2_score(y_test, y_pred)

    results.append({
        "Model": model_name,
        "MAE": mae,
        "RMSE": rmse,
        "R2": r2
    })

    predictions[model_name] = y_pred

    print(f"\nMô hình: {model_name}")
    print("MAE:", round(mae, 4))
    print("RMSE:", round(rmse, 4))
    print("R2:", round(r2, 4))


# ==========================================
# 5. SO SÁNH KẾT QUẢ
# ==========================================

results_df = pd.DataFrame(results)

results_df = results_df.sort_values("RMSE")

results_df.to_csv(
    os.path.join(
        RESULT_DIR,
        "tuned_model_test_comparison.csv"
    ),
    index=False
)

predictions.to_csv(
    os.path.join(
        RESULT_DIR,
        "tuned_model_test_predictions.csv"
    ),
    index=False
)

print("\n========== KẾT QUẢ ĐÁNH GIÁ CUỐI ==========")
print(results_df.to_string(index=False))

print("\nMô hình có RMSE thấp nhất:")
print(results_df.iloc[0]["Model"])

print("\nĐã lưu kết quả tại:", RESULT_DIR)
