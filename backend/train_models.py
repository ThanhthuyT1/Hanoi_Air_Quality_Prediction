
import os
import joblib
import numpy as np
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer

from sklearn.linear_model import LinearRegression
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.svm import SVR

from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


# ==============================
# 1. ĐƯỜNG DẪN DỮ LIỆU
# ==============================

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TRAIN_PATH = os.path.join(
    BASE_DIR, "data", "processed", "split", "train.csv"
)

TEST_PATH = os.path.join(
    BASE_DIR, "data", "processed", "split", "test.csv"
)

MODEL_DIR = os.path.join(BASE_DIR, "models")
RESULT_DIR = os.path.join(BASE_DIR, "results")

os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)


# ==============================
# 2. ĐỌC DỮ LIỆU
# ==============================

train_df = pd.read_csv(TRAIN_PATH)
test_df = pd.read_csv(TEST_PATH)

print("Số mẫu huấn luyện:", len(train_df))
print("Số mẫu kiểm tra:", len(test_df))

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

CATEGORICAL_FEATURES = ["station_id"]

FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

required_columns = FEATURES + [TARGET]

for column in required_columns:
    if column not in train_df.columns or column not in test_df.columns:
        raise ValueError(f"Thiếu cột dữ liệu: {column}")

# Không sử dụng thời gian tương lai hoặc nhãn làm đầu vào
X_train = train_df[FEATURES].copy()
X_test = test_df[FEATURES].copy()

y_train = train_df[TARGET]
y_test = test_df[TARGET]

# Mã trạm được xem là biến phân loại
X_train["station_id"] = X_train["station_id"].astype(str)
X_test["station_id"] = X_test["station_id"].astype(str)


# ==============================
# 3. TIỀN XỬ LÝ ĐẦU VÀO
# ==============================

numeric_pipeline = Pipeline([
    ("imputer", SimpleImputer(strategy="median")),
    ("scaler", StandardScaler())
])

categorical_pipeline = Pipeline([
    ("imputer", SimpleImputer(strategy="most_frequent")),
    ("onehot", OneHotEncoder(handle_unknown="ignore"))
])

preprocessor = ColumnTransformer([
    ("numeric", numeric_pipeline, NUMERIC_FEATURES),
    ("categorical", categorical_pipeline, CATEGORICAL_FEATURES)
])


# ==============================
# 4. KHAI BÁO CÁC MÔ HÌNH
# ==============================

models = {
    "Linear_Regression": LinearRegression(),

    "Decision_Tree": DecisionTreeRegressor(
        max_depth=10,
        random_state=42
    ),

    "Random_Forest": RandomForestRegressor(
        n_estimators=200,
        max_depth=15,
        random_state=42,
        n_jobs=-1
    ),

    "SVR": SVR(
        kernel="rbf",
        C=10,
        epsilon=0.1
    )
}

# XGBoost là mô hình bổ sung nếu thư viện được cài đặt
try:
    from xgboost import XGBRegressor

    models["XGBoost"] = XGBRegressor(
        n_estimators=200,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="reg:squarederror",
        random_state=42,
        n_jobs=-1
    )

except ImportError:
    print("Không tìm thấy XGBoost. Bỏ qua mô hình này.")


# ==============================
# 5. HÀM ĐÁNH GIÁ
# ==============================

def calculate_metrics(actual, predicted):
    return {
        "MAE": mean_absolute_error(actual, predicted),
        "RMSE": np.sqrt(mean_squared_error(actual, predicted)),
        "R2": r2_score(actual, predicted)
    }


results = []
station_results = []
predictions = test_df[
    ["station_id", "datetime_utc", "target_pm25_next_hour"]
].copy()


# ==============================
# 6. BASELINE
# ==============================

# Dự đoán PM2.5 giờ tiếp theo bằng giá trị PM2.5 hiện tại
baseline_predictions = X_test["pm25_mean"].to_numpy()

baseline_metrics = calculate_metrics(
    y_test, baseline_predictions
)

results.append({
    "Model": "Persistence_Baseline",
    **baseline_metrics
})

predictions["Persistence_Baseline"] = baseline_predictions

for station_id in test_df["station_id"].unique():
    mask = test_df["station_id"] == station_id

    metrics = calculate_metrics(
        y_test[mask],
        baseline_predictions[mask.to_numpy()]
    )

    station_results.append({
        "Model": "Persistence_Baseline",
        "station_id": station_id,
        **metrics
    })


# ==============================
# 7. HUẤN LUYỆN VÀ ĐÁNH GIÁ
# ==============================

for model_name, model in models.items():

    print(f"\nĐang huấn luyện: {model_name}")

    pipeline = Pipeline([
        ("preprocessor", preprocessor),
        ("model", model)
    ])

    pipeline.fit(X_train, y_train)

    y_pred = pipeline.predict(X_test)

    metrics = calculate_metrics(y_test, y_pred)

    results.append({
        "Model": model_name,
        **metrics
    })

    predictions[model_name] = y_pred

    # Lưu mô hình
    model_path = os.path.join(
        MODEL_DIR, f"{model_name}.joblib"
    )

    joblib.dump(pipeline, model_path)

    # Đánh giá riêng từng trạm
    for station_id in test_df["station_id"].unique():

        mask = test_df["station_id"] == station_id

        station_metrics = calculate_metrics(
            y_test[mask],
            y_pred[mask.to_numpy()]
        )

        station_results.append({
            "Model": model_name,
            "station_id": station_id,
            **station_metrics
        })

    print("MAE:", round(metrics["MAE"], 4))
    print("RMSE:", round(metrics["RMSE"], 4))
    print("R2:", round(metrics["R2"], 4))


# ==============================
# 8. LƯU KẾT QUẢ
# ==============================

results_df = pd.DataFrame(results)
results_df = results_df.sort_values("RMSE")

station_results_df = pd.DataFrame(station_results)

results_df.to_csv(
    os.path.join(RESULT_DIR, "model_comparison.csv"),
    index=False
)

station_results_df.to_csv(
    os.path.join(RESULT_DIR, "station_model_comparison.csv"),
    index=False
)

predictions.to_csv(
    os.path.join(RESULT_DIR, "test_predictions.csv"),
    index=False
)


# ==============================
# 9. HIỂN THỊ KẾT QUẢ
# ==============================

print("\n========== SO SÁNH CÁC MÔ HÌNH ==========")
print(results_df.to_string(index=False))

print("\n========== KẾT QUẢ THEO TỪNG TRẠM ==========")
print(station_results_df.to_string(index=False))

print("\nMô hình có RMSE thấp nhất:")
print(results_df.iloc[0]["Model"])

print("\nĐã lưu mô hình tại:", MODEL_DIR)
print("Đã lưu kết quả tại:", RESULT_DIR)
