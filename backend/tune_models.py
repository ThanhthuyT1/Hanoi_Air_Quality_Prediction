
import os
import warnings
import joblib
import numpy as np
import pandas as pd

from sklearn.model_selection import TimeSeriesSplit, GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression

from xgboost import XGBRegressor

warnings.filterwarnings("ignore")


# ==========================================
# 1. ĐƯỜNG DẪN
# ==========================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

TRAIN_PATH = os.path.join(
    BASE_DIR,
    "data",
    "processed",
    "split",
    "train.csv"
)

MODEL_DIR = os.path.join(BASE_DIR, "models")
RESULT_DIR = os.path.join(BASE_DIR, "results")

os.makedirs(MODEL_DIR, exist_ok=True)
os.makedirs(RESULT_DIR, exist_ok=True)


# ==========================================
# 2. ĐỌC VÀ KIỂM TRA DỮ LIỆU
# ==========================================

df = pd.read_csv(TRAIN_PATH)

# Chuyển đổi kiểu dữ liệu thời gian
df["datetime_utc"] = pd.to_datetime(
    df["datetime_utc"],
    utc=True,
    errors="coerce"
)

df["next_datetime"] = pd.to_datetime(
    df["next_datetime"],
    utc=True,
    errors="coerce"
)

df["station_id"] = df["station_id"].astype(str)

# Kiểm tra dữ liệu thời gian
if df["datetime_utc"].isna().any():
    raise ValueError("Có datetime_utc không hợp lệ.")

if df["next_datetime"].isna().any():
    raise ValueError("Có next_datetime không hợp lệ.")

# Kiểm tra nhãn dự đoán đúng 1 giờ tiếp theo
time_difference = (
    df["next_datetime"] - df["datetime_utc"]
)

if not (time_difference == pd.Timedelta(hours=1)).all():
    raise ValueError(
        "Phát hiện mẫu có thời gian dự đoán không đúng 1 giờ."
    )

# Sắp xếp theo trạm và thời gian
df = df.sort_values(
    ["station_id", "datetime_utc"]
).reset_index(drop=True)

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

required_columns = FEATURES + [
    TARGET,
    "datetime_utc",
    "next_datetime"
]

for column in required_columns:
    if column not in df.columns:
        raise ValueError(f"Thiếu cột dữ liệu: {column}")

if df[FEATURES + [TARGET]].isna().any().any():
    raise ValueError(
        "Dữ liệu đầu vào hoặc nhãn có giá trị thiếu. "
        "Hãy kiểm tra lại file training."
    )

X = df[FEATURES].copy()
y = df[TARGET].copy()

print("Số mẫu huấn luyện:", len(df))
print("Số trạm:", df["station_id"].nunique())

print("\nKiểu dữ liệu thời gian:")
print(df[["datetime_utc", "next_datetime"]].dtypes)


# ==========================================
# 3. TIỀN XỬ LÝ
# ==========================================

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


# ==========================================
# 4. TẠO TIME SERIES CROSS VALIDATION
# ==========================================

splits = []

N_SPLITS = 4

for station_id, station_df in df.groupby("station_id"):

    station_df = station_df.sort_values(
        "datetime_utc"
    )

    station_indices = station_df.index.to_numpy()

    print(f"\nTạo fold cho trạm: {station_id}")
    print("Số mẫu:", len(station_df))

    tscv = TimeSeriesSplit(n_splits=N_SPLITS)

    for fold, (train_idx, val_idx) in enumerate(
        tscv.split(station_df),
        start=1
    ):

        # Lấy các mẫu theo vị trí trong trạm
        train_data = station_df.iloc[train_idx]
        val_data = station_df.iloc[val_idx]

        validation_start = val_data[
            "datetime_utc"
        ].min()

        # Loại bỏ các mẫu train có thời điểm nhãn
        # chạm hoặc vượt thời điểm bắt đầu validation
        safe_train = train_data[
            train_data["next_datetime"] < validation_start
        ]

        if len(safe_train) == 0:
            print(f"Fold {fold}: Không đủ dữ liệu, bỏ qua.")
            continue

        train_global_idx = safe_train.index.to_numpy()
        val_global_idx = val_data.index.to_numpy()

        splits.append((
            train_global_idx,
            val_global_idx
        ))

        # Kiểm tra rò rỉ thời gian
        last_train_target = safe_train[
            "next_datetime"
        ].max()

        if last_train_target >= validation_start:
            raise ValueError(
                f"Phát hiện rò rỉ thời gian tại trạm {station_id}"
            )

        print(
            f"Fold {fold}: "
            f"Train={len(train_global_idx)}, "
            f"Validation={len(val_global_idx)}"
        )

if len(splits) == 0:
    raise ValueError("Không tạo được fold để huấn luyện.")

print("\nTổng số fold:", len(splits))
print("Kiểm tra rò rỉ thời gian: ĐẠT")


# ==========================================
# 5. LINEAR REGRESSION
# ==========================================

lr_pipeline = Pipeline([
    ("preprocessor", preprocessor),
    ("model", LinearRegression())
])

lr_params = {
    "model__fit_intercept": [True, False],
    "model__positive": [True, False]
}


# ==========================================
# 6. XGBOOST
# ==========================================

xgb_pipeline = Pipeline([
    ("preprocessor", preprocessor),
    ("model", XGBRegressor(
        objective="reg:squarederror",
        random_state=42,
        n_jobs=1,
        verbosity=0
    ))
])

xgb_params = {
    "model__n_estimators": [100, 200],
    "model__max_depth": [3, 5],
    "model__learning_rate": [0.03, 0.05],
    "model__subsample": [0.8],
    "model__colsample_bytree": [0.8]
}


# ==========================================
# 7. HÀM TỐI ƯU MÔ HÌNH
# ==========================================

def tune_model(name, pipeline, params):

    print("\n" + "=" * 55)
    print("ĐANG TỐI ƯU:", name)
    print("=" * 55)

    search = GridSearchCV(
        estimator=pipeline,
        param_grid=params,
        scoring="neg_root_mean_squared_error",
        cv=splits,
        n_jobs=-1,
        verbose=1,
        refit=True,
        error_score="raise"
    )

    search.fit(X, y)

    best_rmse = -search.best_score_

    print("\nMô hình:", name)
    print("Tham số tốt nhất:")
    print(search.best_params_)

    print(
        "RMSE Cross-validation:",
        round(best_rmse, 4)
    )

    # Lưu mô hình đã tối ưu
    model_path = os.path.join(
        MODEL_DIR,
        f"{name}_tuned.joblib"
    )

    joblib.dump(
        search.best_estimator_,
        model_path
    )

    return {
        "Model": name,
        "Best_RMSE_CV": best_rmse,
        "Best_Params": str(search.best_params_),
        "Best_Model_Path": model_path
    }


# ==========================================
# 8. THỰC HIỆN TỐI ƯU
# ==========================================

results = []

# Tối ưu Linear Regression
lr_result = tune_model(
    "Linear_Regression",
    lr_pipeline,
    lr_params
)

results.append(lr_result)

# Tối ưu XGBoost
xgb_result = tune_model(
    "XGBoost",
    xgb_pipeline,
    xgb_params
)

results.append(xgb_result)


# ==========================================
# 9. LƯU KẾT QUẢ
# ==========================================

results_df = pd.DataFrame(results)

results_df = results_df.sort_values(
    "Best_RMSE_CV"
).reset_index(drop=True)

result_path = os.path.join(
    RESULT_DIR,
    "tuning_results.csv"
)

results_df.to_csv(
    result_path,
    index=False
)

print("\n" + "=" * 55)
print("KẾT QUẢ TỐI ƯU MÔ HÌNH")
print("=" * 55)

print(
    results_df[
        ["Model", "Best_RMSE_CV", "Best_Params"]
    ].to_string(index=False)
)

print("\nMô hình tốt nhất theo RMSE Cross-validation:")
print(results_df.iloc[0]["Model"])

print("\nĐã lưu kết quả:", result_path)
print("Đã lưu mô hình:", MODEL_DIR)
