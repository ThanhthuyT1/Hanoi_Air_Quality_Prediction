from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DL = ROOT / "results/deep_learning"
RESULTS = ROOT / "results"

xgb_path = RESULTS / "tuned_model_test_predictions.csv"
lstm_path = DL / "lstm_test_predictions.csv"
gru_path = DL / "gru_test_predictions.csv"

xgb = pd.read_csv(xgb_path)
lstm = pd.read_csv(lstm_path)
gru = pd.read_csv(gru_path)

for df in (xgb, lstm, gru):
    df["station_id"] = df["station_id"].astype(str)
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)

# Chuẩn hóa tên cột
xgb = xgb.rename(columns={
    "target_pm25_next_hour": "actual",
    "XGBoost_Tuned": "XGBoost"
})

def select(df, name):
    return df[["station_id", "datetime_utc", "actual", "predicted"]].rename(
        columns={"predicted": name}
    )

lstm = select(lstm, "LSTM")
gru = select(gru, "GRU")

merged = xgb[["station_id", "datetime_utc", "actual", "XGBoost"]]
merged = merged.merge(lstm, on=["station_id", "datetime_utc", "actual"], how="inner")
merged = merged.merge(gru, on=["station_id", "datetime_utc", "actual"], how="inner")

if merged.empty:
    raise ValueError("Không tìm được các mẫu Test chung giữa ba mô hình.")

def metrics(actual, pred):
    error = pred - actual
    mae = np.mean(np.abs(error))
    rmse = np.sqrt(np.mean(error ** 2))
    denom = np.sum((actual - actual.mean()) ** 2)
    r2 = 1 - np.sum(error ** 2) / denom if denom else np.nan
    return {
        "MAE": mae,
        "RMSE": rmse,
        "R2": r2
    }

rows = []
for model in ["XGBoost", "LSTM", "GRU"]:
    rows.append({"Model": model, **metrics(
        merged["actual"].to_numpy(),
        merged[model].to_numpy()
    )})

report = pd.DataFrame(rows).sort_values("RMSE")
report.to_csv(DL / "fair_test_comparison.csv", index=False)
merged.to_csv(DL / "fair_test_predictions.csv", index=False)

print("Số mẫu Test chung:", len(merged))
print("\nSO SÁNH TRÊN CÙNG TẬP TEST")
print(report.round(4).to_string(index=False))
print("\nĐã lưu:")
print(DL / "fair_test_comparison.csv")
print(DL / "fair_test_predictions.csv")
