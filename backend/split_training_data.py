
from pathlib import Path
import pandas as pd


# ==================================================
# 1. CẤU HÌNH
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    ROOT_DIR
    / "data"
    / "processed"
    / "hanoi_pm25_training.csv"
)

OUTPUT_DIR = (
    ROOT_DIR
    / "data"
    / "processed"
    / "split"
)

TRAIN_FILE = OUTPUT_DIR / "train.csv"
TEST_FILE = OUTPUT_DIR / "test.csv"
REPORT_FILE = OUTPUT_DIR / "split_report.csv"

TRAIN_RATIO = 0.8


# ==================================================
# 2. ĐỌC VÀ KIỂM TRA DỮ LIỆU
# ==================================================

def load_data():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Không tìm thấy file dữ liệu: {INPUT_FILE}"
        )

    df = pd.read_csv(INPUT_FILE)

    required_columns = [
        "datetime_utc",
        "next_datetime",
        "station_id",
        "station_name",
        "target_pm25_next_hour"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Dữ liệu thiếu các cột: {missing_columns}"
        )

    # Chuyển đổi thời gian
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

    # Chuyển đổi dữ liệu số
    df["station_id"] = pd.to_numeric(
        df["station_id"],
        errors="coerce"
    )

    df["target_pm25_next_hour"] = pd.to_numeric(
        df["target_pm25_next_hour"],
        errors="coerce"
    )

    # Loại bỏ dữ liệu không hợp lệ
    df = df.dropna(
        subset=[
            "datetime_utc",
            "next_datetime",
            "station_id",
            "target_pm25_next_hour"
        ]
    )

    df["station_id"] = df["station_id"].astype(int)

    # Kiểm tra nhãn phải đúng sau 1 giờ
    valid_target = (
        df["next_datetime"] - df["datetime_utc"]
    ) == pd.Timedelta(hours=1)

    df = df[valid_target].copy()

    # Sắp xếp theo trạm và thời gian
    df = df.sort_values(
        ["station_id", "datetime_utc"]
    ).reset_index(drop=True)

    # Kiểm tra trùng lặp
    duplicates = df.duplicated(
        subset=["station_id", "datetime_utc"]
    ).sum()

    if duplicates > 0:
        raise ValueError(
            f"Phát hiện {duplicates} mẫu bị trùng."
        )

    return df


# ==================================================
# 3. CHIA TRAIN VÀ TEST THEO THỜI GIAN
# ==================================================

def split_data(df):

    train_parts = []
    test_parts = []
    reports = []

    for station_id, group in df.groupby("station_id"):

        group = group.sort_values(
            "datetime_utc"
        ).reset_index(drop=True)

        total = len(group)

        if total < 2:
            print(
                f"Bỏ qua sensor {station_id}: "
                "không đủ dữ liệu để chia."
            )
            continue

        # Xác định vị trí chia 80/20
        split_index = int(total * TRAIN_RATIO)

        train = group.iloc[:split_index].copy()
        test = group.iloc[split_index:].copy()

        if train.empty or test.empty:
            print(
                f"Bỏ qua sensor {station_id}: "
                "tập Train hoặc Test rỗng."
            )
            continue

        # Thời điểm bắt đầu của tập Test
        test_start = test["datetime_utc"].min()

        # ==================================================
        # FIX TARGET LEAKAGE
        # ==================================================

        # Chỉ giữ mẫu Train có thời điểm nhãn
        # nằm hoàn toàn trước thời điểm bắt đầu Test.
        train = train[
            train["next_datetime"] < test_start
        ].copy()

        if train.empty:
            print(
                f"Bỏ qua sensor {station_id}: "
                "không còn mẫu Train hợp lệ."
            )
            continue

        # Kiểm tra thời gian sau khi chia
        train_end = train["next_datetime"].max()
        test_start = test["datetime_utc"].min()

        if train_end >= test_start:
            raise ValueError(
                f"Lỗi rò rỉ dữ liệu tại sensor {station_id}"
            )

        train_parts.append(train)
        test_parts.append(test)

        reports.append({
            "station_id": station_id,
            "station_name": group["station_name"].iloc[0],
            "total_samples": total,
            "train_samples": len(train),
            "test_samples": len(test),
            "train_percent": round(
                len(train) / total * 100, 2
            ),
            "test_percent": round(
                len(test) / total * 100, 2
            ),
            "train_start": train["datetime_utc"].min(),
            "train_end": train["datetime_utc"].max(),
            "train_last_target_time": train["next_datetime"].max(),
            "test_start": test["datetime_utc"].min(),
            "test_end": test["datetime_utc"].max()
        })

    if not train_parts or not test_parts:
        raise ValueError(
            "Không tạo được tập Train/Test hợp lệ."
        )

    train_df = pd.concat(
        train_parts,
        ignore_index=True
    )

    test_df = pd.concat(
        test_parts,
        ignore_index=True
    )

    report_df = pd.DataFrame(reports)

    return train_df, test_df, report_df


# ==================================================
# 4. KIỂM TRA RÒ RỈ DỮ LIỆU
# ==================================================

def validate_split(train_df, test_df):

    print("\n========== KIỂM TRA TRAIN/TEST ==========")

    for station_id in train_df["station_id"].unique():

        train_station = train_df[
            train_df["station_id"] == station_id
        ]

        test_station = test_df[
            test_df["station_id"] == station_id
        ]

        train_last_target = (
            train_station["next_datetime"].max()
        )

        test_start = (
            test_station["datetime_utc"].min()
        )

        station_name = (
            train_station["station_name"].iloc[0]
        )

        print(f"\nTrạm: {station_name}")
        print("Train kết thúc:", train_station["datetime_utc"].max())
        print("Nhãn Train cuối:", train_last_target)
        print("Test bắt đầu:", test_start)

        if train_last_target >= test_start:
            raise ValueError(
                f"Phát hiện target leakage tại sensor {station_id}"
            )

    print("\nKiểm tra thứ tự thời gian: ĐẠT")
    print("Kiểm tra rò rỉ nhãn: ĐẠT")


# ==================================================
# 5. LƯU KẾT QUẢ
# ==================================================

def save_results(train_df, test_df, report_df):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    train_df.to_csv(
        TRAIN_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    test_df.to_csv(
        TEST_FILE,
        index=False,
        encoding="utf-8-sig"
    )

    report_df.to_csv(
        REPORT_FILE,
        index=False,
        encoding="utf-8-sig"
    )


# ==================================================
# 6. CHƯƠNG TRÌNH CHÍNH
# ==================================================

def main():

    print("ĐANG ĐỌC DỮ LIỆU HUẤN LUYỆN...")

    df = load_data()

    print("Tổng số mẫu:", len(df))
    print("Số trạm:", df["station_id"].nunique())

    print("\nĐANG CHIA TRAIN/TEST THEO THỜI GIAN...")

    train_df, test_df, report_df = split_data(df)

    # Kiểm tra trước khi lưu
    validate_split(train_df, test_df)

    # Lưu kết quả
    save_results(
        train_df,
        test_df,
        report_df
    )

    # Hiển thị kết quả
    print("\n========== KẾT QUẢ ==========")

    print("Tổng số mẫu:", len(train_df) + len(test_df))
    print("Số mẫu Train:", len(train_df))
    print("Số mẫu Test:", len(test_df))

    print("\nBÁO CÁO THEO TRẠM:")

    print(
        report_df.to_string(index=False)
    )

    print("\nĐÃ LƯU CÁC FILE:")

    print(TRAIN_FILE)
    print(TEST_FILE)
    print(REPORT_FILE)

    print("\nHOÀN THÀNH CHIA DỮ LIỆU!")


if __name__ == "__main__":
    main()
