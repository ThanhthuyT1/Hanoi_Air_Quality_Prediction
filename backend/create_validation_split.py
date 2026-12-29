from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data/processed/split/train.csv"
OUT = ROOT / "data/processed/validation"

OUT.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(SOURCE)
df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], utc=True)
df["next_datetime"] = pd.to_datetime(df["next_datetime"], utc=True)

train_parts = []
val_parts = []
reports = []

for sid, group in df.groupby("station_id"):
    group = group.sort_values("datetime_utc").reset_index(drop=True)

    split_index = int(len(group) * 0.8)
    train = group.iloc[:split_index].copy()
    val = group.iloc[split_index:].copy()

    if train.empty or val.empty:
        raise ValueError(f"Không đủ dữ liệu tại trạm {sid}")

    validation_start = val["datetime_utc"].min()

    # Loại mẫu Train có nhãn chạm hoặc vượt Validation
    train = train[train["next_datetime"] < validation_start].copy()

    if train.empty:
        raise ValueError(f"Không còn mẫu Train hợp lệ tại trạm {sid}")

    if train["next_datetime"].max() >= validation_start:
        raise ValueError(f"Phát hiện rò rỉ dữ liệu tại trạm {sid}")

    train_parts.append(train)
    val_parts.append(val)

    reports.append({
        "station_id": sid,
        "train_samples": len(train),
        "validation_samples": len(val),
        "train_last_target": train["next_datetime"].max(),
        "validation_start": validation_start,
        "validation_end": val["datetime_utc"].max()
    })

train_df = pd.concat(train_parts, ignore_index=True)
val_df = pd.concat(val_parts, ignore_index=True)
report = pd.DataFrame(reports)

train_df.to_csv(OUT / "train.csv", index=False)
val_df.to_csv(OUT / "validation.csv", index=False)
report.to_csv(OUT / "validation_split_report.csv", index=False)

print("ĐÃ TẠO VALIDATION")
print("Train:", len(train_df))
print("Validation:", len(val_df))
print(report.to_string(index=False))
print("\nKiểm tra rò rỉ:")
for sid in train_df["station_id"].unique():
    a = train_df[train_df.station_id == sid]
    b = val_df[val_df.station_id == sid]
    assert a.next_datetime.max() < b.datetime_utc.min()

print("ĐẠT – không phát hiện rò rỉ nhãn.")
