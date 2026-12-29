from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from sklearn.base import clone
from sklearn.metrics import (
    confusion_matrix,
    ConfusionMatrixDisplay,
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    precision_recall_curve
)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/processed"
SPLIT = DATA / "split"
VAL_DIR = DATA / "validation"
MODEL_PATH = ROOT / "models/XGBoost_tuned.joblib"
OUT = ROOT / "results/confusion_matrix"
OUT.mkdir(parents=True, exist_ok=True)

TARGET = "target_pm25_next_hour"
FEATURES = [
    "pm25_mean", "pm25_lag_1", "pm25_lag_2",
    "pm25_lag_3", "pm25_lag_24",
    "pm25_rolling_mean_3h", "pm25_rolling_mean_24h",
    "hour", "day_of_week", "month",
    "hour_sin", "hour_cos", "day_sin", "day_cos",
    "station_id"
]

DEFAULT_THRESHOLDS = [25, 50, 80, 150, 250]
CLASS_NAMES = ["Tốt", "Trung bình", "Kém", "Xấu", "Rất xấu", "Nguy hại"]

def load_xy(path):
    df = pd.read_csv(path)
    missing = [c for c in FEATURES + [TARGET] if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name} thiếu cột: {missing}")

    X = df[FEATURES].copy()
    X["station_id"] = X["station_id"].astype(str)
    y = pd.to_numeric(df[TARGET], errors="coerce")

    valid = y.notna()
    return df.loc[valid].reset_index(drop=True), X.loc[valid].reset_index(drop=True), y.loc[valid].to_numpy()

def classify(values, thresholds):
    return np.digitize(values, thresholds, right=True)

def save_confusion(y_true, y_pred, labels, title, filename):
    cm = confusion_matrix(y_true, y_pred, labels=range(len(labels)))
    fig, ax = plt.subplots(figsize=(8, 7))
    disp = ConfusionMatrixDisplay(cm, display_labels=labels)
    disp.plot(ax=ax, cmap="Blues", values_format="d", colorbar=False)
    ax.set_title(title)
    ax.set_xlabel("Nhãn dự đoán")
    ax.set_ylabel("Nhãn thực tế")
    plt.xticks(rotation=25, ha="right")
    plt.tight_layout()
    fig.savefig(OUT / filename, dpi=160)
    plt.close(fig)
    return cm

def binary_metrics(y_true, y_pred):
    return {
        "Accuracy": accuracy_score(y_true, y_pred),
        "Precision": precision_score(y_true, y_pred, zero_division=0),
        "Recall": recall_score(y_true, y_pred, zero_division=0),
        "F1": f1_score(y_true, y_pred, zero_division=0)
    }

print("Đọc dữ liệu...")
train_df, X_train, y_train = load_xy(VAL_DIR / "train.csv")
val_df, X_val, y_val = load_xy(VAL_DIR / "validation.csv")
test_df, X_test, y_test = load_xy(SPLIT / "test.csv")

print("Train:", len(y_train), "| Validation:", len(y_val), "| Test:", len(y_test))

print("\nTải XGBoost Tuned...")
base_model = joblib.load(MODEL_PATH)

# Validation: huấn luyện lại trên phần Train mới, không sử dụng Validation.
validation_model = clone(base_model)
validation_model.fit(X_train, y_train)
val_pred = np.maximum(0, validation_model.predict(X_val))

# Test: dùng mô hình hiện tại đã được huấn luyện trên toàn bộ train.csv gốc.
test_pred = np.maximum(0, base_model.predict(X_test))

# 1. Ma trận nhầm lẫn 6 mức với ngưỡng mặc định.
val_actual_class = classify(y_val, DEFAULT_THRESHOLDS)
val_pred_class = classify(val_pred, DEFAULT_THRESHOLDS)
test_actual_class = classify(y_test, DEFAULT_THRESHOLDS)
test_pred_class = classify(test_pred, DEFAULT_THRESHOLDS)

save_confusion(
    val_actual_class, val_pred_class, CLASS_NAMES,
    "Confusion Matrix 6 mức - Validation (ngưỡng mặc định)",
    "multiclass_validation_default.png"
)
save_confusion(
    test_actual_class, test_pred_class, CLASS_NAMES,
    "Confusion Matrix 6 mức - Test (ngưỡng mặc định)",
    "multiclass_test_default.png"
)

# 2. Tìm ngưỡng nhị phân tối ưu trên Validation.
# Positive: PM2.5 > 25 µg/m³.
val_binary_true = (y_val > 25).astype(int)
precision, recall, thresholds = precision_recall_curve(
    val_binary_true, val_pred
)

if len(thresholds) == 0:
    raise ValueError("Không đủ dữ liệu để tìm ngưỡng tối ưu.")

p = precision[:-1]
r = recall[:-1]
f1_values = 2 * p * r / np.maximum(p + r, 1e-12)

best_index = int(np.nanargmax(f1_values))
optimal_threshold = float(thresholds[best_index])

print("\nNgưỡng mặc định:", 25)
print("Ngưỡng tối ưu theo F1 trên Validation:", round(optimal_threshold, 4))

# 3. So sánh mặc định và tối ưu trên Validation và Test.
rows = []
for dataset_name, actual, predicted in [
    ("Validation", y_val, val_pred),
    ("Test", y_test, test_pred)
]:
    true_binary = (actual > 25).astype(int)

    for method, threshold in [
        ("Mặc định", 25.0),
        ("Tối ưu Validation", optimal_threshold)
    ]:
        pred_binary = (predicted > threshold).astype(int)
        metrics = binary_metrics(true_binary, pred_binary)

        rows.append({
            "Dataset": dataset_name,
            "Threshold_Type": method,
            "Threshold_ug_m3": threshold,
            "Positive_Class": "PM2.5 > 25 µg/m³",
            **metrics
        })

        cm = confusion_matrix(true_binary, pred_binary, labels=[0, 1])
        filename = (
            f"binary_{dataset_name.lower()}_"
            f"{'default' if method == 'Mặc định' else 'optimal'}.png"
        )
        save_confusion(
            true_binary, pred_binary,
            ["Không vượt ngưỡng", "Vượt ngưỡng"],
            f"Confusion Matrix - {dataset_name} - {method}",
            filename
        )

metrics_df = pd.DataFrame(rows)
metrics_df.to_csv(OUT / "threshold_comparison.csv", index=False)

summary = {
    "default_threshold": 25.0,
    "optimal_threshold": optimal_threshold,
    "optimization_metric": "F1-score",
    "optimization_dataset": "Validation",
    "positive_class": "PM2.5 > 25 µg/m³",
    "multiclass_default_thresholds": DEFAULT_THRESHOLDS,
    "multiclass_labels": CLASS_NAMES
}
(OUT / "threshold_config.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print("\n========== SO SÁNH NGƯỠNG ==========")
print(metrics_df.round(4).to_string(index=False))
print("\nĐã lưu kết quả tại:", OUT)
print("Không thay đổi mô hình dự đoán trực tuyến.")
