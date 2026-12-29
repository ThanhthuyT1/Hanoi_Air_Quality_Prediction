
import os
import math
import joblib
import numpy as np
import pandas as pd
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import json

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS


# ==================================================
# 1. KHỞI TẠO ỨNG DỤNG
# ==================================================

app = Flask(__name__)
CORS(app)

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

MODEL_PATH = os.path.join(
    BASE_DIR, "models", "XGBoost_tuned.joblib"
)

HISTORY_PATH = os.path.join(
    BASE_DIR,
    "data",
    "processed",
    "hanoi_pm25_historical_hourly.csv"
)
LIVE_DB_PATH = os.path.join(
    BASE_DIR,
    "data",
    "live",
    "openaq_live.db"
)

# API công khai trên VPS; local backend chỉ đọc dữ liệu lịch sử mới nhất.
VPS_API_BASE = "https://hanoi-air-quality.duckdns.org/api"
STATION_LOCATION_IDS = {
    13502151: 4946812,
    13502154: 4946813,
    14581375: 6123215
}

# ==================================================
# 2. DANH SÁCH TRẠM
# ==================================================

STATIONS = {
    13502151: "Công viên Nhân Chính",
    13502154: "Đường Giải Phóng - ĐHBK",
    14581375: "Dragon"
}


# ==================================================
# 3. ĐẶC TRƯNG ĐẦU VÀO CỦA MÔ HÌNH
# ==================================================

FEATURE_COLUMNS = [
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
    "day_cos",
    "station_id"
]


# ==================================================
# 4. TẢI MÔ HÌNH
# ==================================================

if not os.path.exists(MODEL_PATH):
    raise FileNotFoundError(
        f"Không tìm thấy mô hình: {MODEL_PATH}"
    )

model = joblib.load(MODEL_PATH)

print("Đã tải mô hình XGBoost Tuned thành công!")


# ==================================================
# 5. HÀM ĐỌC VÀ CHUẨN HÓA DỮ LIỆU LỊCH SỬ
# ==================================================

def load_history_data():

    if not os.path.exists(HISTORY_PATH):
        raise FileNotFoundError(
            f"Không tìm thấy dữ liệu: {HISTORY_PATH}"
        )

    df = pd.read_csv(HISTORY_PATH)

    required_columns = [
        "datetime_utc",
        "pm25_mean",
        "sensor_id"
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"File dữ liệu thiếu cột: {missing_columns}"
        )

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
        utc=True,
        errors="coerce"
    )

    df["pm25_mean"] = pd.to_numeric(
        df["pm25_mean"],
        errors="coerce"
    )

    df["sensor_id"] = pd.to_numeric(
        df["sensor_id"],
        errors="coerce"
    )

    df = df.dropna(
        subset=[
            "datetime_utc",
            "pm25_mean",
            "sensor_id"
        ]
    )

    df = df[df["pm25_mean"] >= 0]

    df["sensor_id"] = df["sensor_id"].astype(int)

    df = df.sort_values(
        ["sensor_id", "datetime_utc"]
    )

    df = df.drop_duplicates(
        subset=["sensor_id", "datetime_utc"],
        keep="last"
    )

    return df.reset_index(drop=True)


# ==================================================
# 6. ĐÁNH GIÁ CHẤT LƯỢNG KHÔNG KHÍ THEO PM2.5
# ==================================================
# ==================================================
# ĐỌC DỮ LIỆU PM2.5 TỪ SQLITE
# ==================================================

def load_live_data(station_id):

    if not os.path.exists(LIVE_DB_PATH):
        raise FileNotFoundError(
            f"Không tìm thấy database: {LIVE_DB_PATH}"
        )

    conn = sqlite3.connect(LIVE_DB_PATH)

    try:
        df = pd.read_sql_query(
            """
            SELECT
                sensor_id,
                datetime_utc,
                pm25_mean,
                unit,
                fetched_at
            FROM pm25_hourly
            WHERE sensor_id = ?
            ORDER BY datetime_utc ASC
            """,
            conn,
            params=(station_id,)
        )
    finally:
        conn.close()

    if df.empty:
        return df

    df["datetime_utc"] = pd.to_datetime(
        df["datetime_utc"],
        utc=True,
        errors="coerce"
    )

    df["pm25_mean"] = pd.to_numeric(
        df["pm25_mean"],
        errors="coerce"
    )

    df = df.dropna(
        subset=["datetime_utc", "pm25_mean"]
    )

    df = df[df["pm25_mean"] >= 0]

    return df.sort_values(
        "datetime_utc"
    ).reset_index(drop=True)

# ==================================================
# LẤY 25 GIỜ DỮ LIỆU HỢP LỆ ĐỂ DỰ ĐOÁN
# ==================================================

def get_latest_25_hours(station_id):

    df = load_live_data(station_id)

    if len(df) < 25:
        raise ValueError(
            f"Trạm chỉ có {len(df)} bản ghi, cần tối thiểu 25 giờ."
        )

    latest_25 = df.tail(25).copy()

    timestamps = latest_25["datetime_utc"].sort_values()

    differences = timestamps.diff().dropna()

    if not differences.eq(pd.Timedelta(hours=1)).all():
        raise ValueError(
            "Dữ liệu không có đủ 25 giờ liên tiếp."
        )

    latest_time = timestamps.iloc[-1].to_pydatetime()

    now = datetime.now(timezone.utc)

    age_hours = (now - latest_time).total_seconds() / 3600

    if age_hours > 2:
        raise ValueError(
            f"Dữ liệu mới nhất đã cũ {age_hours:.2f} giờ. "
            "Không thể thực hiện dự đoán."
        )

    target_time = latest_time + timedelta(hours=1)

    if target_time + timedelta(hours=1) <= now:
        raise ValueError(
            "Khoảng thời gian cần dự đoán đã kết thúc. "
            "Vui lòng chờ dữ liệu đo mới từ OpenAQ."
        )

    values = latest_25["pm25_mean"].astype(float).tolist()

    return {
        "values": values,
        "timestamp": latest_time.isoformat(),
        "latest_time": latest_time,
        "measurement_end_time": latest_time + timedelta(hours=1),
        "target_time": target_time,
        "age_hours": age_hours
    }

def classify_pm25(pm25):

    concentration = max(0.0, float(pm25))

    # Các ngưỡng nồng độ PM2.5 dùng để phân loại tham khảo.
    # Đây không phải phép tính VN_AQI chính thức.
    if concentration <= 25:
        level = "Tốt"
        color = "success"
        advice = (
            "Chất lượng không khí tốt. "
            "Có thể sinh hoạt và hoạt động ngoài trời bình thường."
        )

    elif concentration <= 50:
        level = "Trung bình"
        color = "warning"
        advice = (
            "Chất lượng không khí ở mức trung bình. "
            "Người nhạy cảm nên chú ý khi hoạt động ngoài trời."
        )

    elif concentration <= 80:
        level = "Kém"
        color = "orange"
        advice = (
            "Chất lượng không khí kém. "
            "Nhóm nhạy cảm nên hạn chế hoạt động ngoài trời kéo dài."
        )

    elif concentration <= 150:
        level = "Xấu"
        color = "danger"
        advice = (
            "Nên hạn chế hoạt động ngoài trời, "
            "đặc biệt đối với trẻ em và người nhạy cảm."
        )

    elif concentration <= 250:
        level = "Rất xấu"
        color = "purple"
        advice = (
            "Nên hạn chế ra ngoài. "
            "Nếu phải ra ngoài, nên sử dụng biện pháp bảo vệ phù hợp."
        )

    else:
        level = "Nguy hại"
        color = "dark"
        advice = (
            "Mức ô nhiễm rất cao. "
            "Nên tránh hoạt động ngoài trời và theo dõi khuyến cáo sức khỏe."
        )

    return {
        "pm25": round(concentration, 2),
        "level": level,
        "color": color,
        "advice": advice
    }


# ==================================================
# 7. CHUẨN HÓA THỜI GIAN UTC
# ==================================================

def get_current_time(timestamp=None):

    if timestamp:

        current_time = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )

        if current_time.tzinfo is None:
            current_time = current_time.replace(
                tzinfo=timezone.utc
            )

        current_time = current_time.astimezone(
            timezone.utc
        )

    else:

        current_time = datetime.now(timezone.utc)

    # Dữ liệu huấn luyện được tổng hợp theo giờ UTC
    return current_time.replace(
        minute=0,
        second=0,
        microsecond=0
    )


# ==================================================
# 8. TẠO ĐẶC TRƯNG ĐẦU VÀO
# ==================================================

def create_features(values, station_id, timestamp=None):

    values = np.asarray(values, dtype=float)

    if len(values) != 25:
        raise ValueError(
            "Cần đúng 25 giá trị PM2.5."
        )

    current_value = values[-1]

    current_time = get_current_time(timestamp)

    hour = current_time.hour
    day_of_week = current_time.weekday()
    month = current_time.month

    features = {

        "pm25_mean": current_value,

        "pm25_lag_1": values[-2],
        "pm25_lag_2": values[-3],
        "pm25_lag_3": values[-4],
        "pm25_lag_24": values[0],

        # 3 giờ trước, không bao gồm giờ hiện tại
        "pm25_rolling_mean_3h": np.mean(
            values[-4:-1]
        ),

        # 24 giờ trước, không bao gồm giờ hiện tại
        "pm25_rolling_mean_24h": np.mean(
            values[:24]
        ),

        "hour": hour,
        "day_of_week": day_of_week,
        "month": month,

        "hour_sin": math.sin(
            2 * math.pi * hour / 24
        ),

        "hour_cos": math.cos(
            2 * math.pi * hour / 24
        ),

        "day_sin": math.sin(
            2 * math.pi * day_of_week / 7
        ),

        "day_cos": math.cos(
            2 * math.pi * day_of_week / 7
        ),

        "station_id": int(station_id)
    }

    return features, current_time


# ==================================================
# 9. API TRANG CHỦ
# ==================================================

@app.route("/", methods=["GET"])
def home():

    return jsonify({
        "message": "Hanoi Air Quality Prediction API",
        "status": "running",
        "model": "XGBoost Tuned"
    })


# ==================================================
# 10. API DANH SÁCH TRẠM
# ==================================================


@app.route("/api/stations", methods=["GET"])
def get_stations():

    stations = []

    now = datetime.now(timezone.utc)

    for station_id, station_name in STATIONS.items():

        df = load_live_data(station_id)

        if df.empty:
            stations.append({
                "station_id": str(station_id),
                "station_name": station_name,
                "status": "no_data",
                "status_label": "Chưa có dữ liệu",
                "status_message": "Trạm chưa có dữ liệu quan trắc.",
                "latest_time": None,
                "age_hours": None
            })
            continue

        # Lấy thời điểm quan trắc mới nhất
        latest_time = df["datetime_utc"].max().to_pydatetime()

        # Tính tuổi dữ liệu theo UTC
        age_hours = (now - latest_time).total_seconds() / 3600

        if age_hours < -0.25:
            status = "unknown"
            status_label = "Thời gian bất thường"
            status_message = "Thời điểm quan trắc nằm trong tương lai."

        elif age_hours <= 2:
            status = "fresh"
            status_label = "Mới cập nhật"
            status_message = "Dữ liệu quan trắc còn mới."

        elif age_hours <= 6:
            status = "waiting"
            status_label = "Đang chờ cập nhật"
            status_message = "Trạm chưa có dữ liệu mới theo chu kỳ dự kiến."

        else:
            status = "stale"
            status_label = "Dữ liệu cũ"
            status_message = "Trạm đã lâu chưa nhận được dữ liệu mới."

        stations.append({
            "station_id": str(station_id),
            "station_name": station_name,
            "status": status,
            "status_label": status_label,
            "status_message": status_message,
            "latest_time": latest_time.isoformat(),
            "measurement_end_time": (
                latest_time + timedelta(hours=1)
            ).isoformat(),
            "age_hours": round(max(age_hours, 0), 2)
        })

    return jsonify({
        "success": True,
        "stations": stations
    })



# ==================================================
# 11. API DỮ LIỆU LỊCH SỬ
# ==================================================

@app.route("/api/history", methods=["GET"])
def get_history():
    try:
        station_id = request.args.get("station_id", "13502151")

        try:
            station_id = int(station_id)
        except (ValueError, TypeError):
            return jsonify({
                "success": False,
                "message": "Mã trạm không hợp lệ."
            }), 400

        if station_id not in STATIONS:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy trạm."
            }), 400

        # Đọc dữ liệu lịch sử từ CSV
        history_df = load_history_data()
        history_df = history_df[
            history_df["sensor_id"] == station_id
        ].copy()

        # Đọc dữ liệu mới từ SQLite
        live_df = load_live_data(station_id)

        # Chuẩn hóa dữ liệu hai nguồn
        columns = ["sensor_id", "datetime_utc", "pm25_mean",
                   "coverage_percent"]

        if "coverage_percent" not in history_df.columns:
            history_df["coverage_percent"] = None

        if not live_df.empty:
            live_df = live_df.copy()
            live_df["coverage_percent"] = None

        # Gộp dữ liệu, ưu tiên OpenAQ SQLite khi trùng thời điểm
        frames = []

        if not history_df.empty:
            frames.append(history_df[columns])

        if not live_df.empty:
            frames.append(live_df[columns])

        if not frames:
            return jsonify({
                "success": True,
                "station_id": str(station_id),
                "station_name": STATIONS[station_id],
                "total_records": 0,
                "data_source": "Historical CSV + OpenAQ SQLite",
                "data": []
            })

        df = pd.concat(frames, ignore_index=True)

        df["datetime_utc"] = pd.to_datetime(
            df["datetime_utc"], utc=True
        )

        df = df.dropna(subset=["datetime_utc", "pm25_mean"])

        df = df.drop_duplicates(
            subset=["sensor_id", "datetime_utc"],
            keep="last"
        )

        df = df.sort_values("datetime_utc")

        # Lấy 168 giờ gần nhất tính từ bản ghi mới nhất
        latest_time = df["datetime_utc"].max()
        start_time = latest_time - timedelta(hours=168)

        df = df[df["datetime_utc"] >= start_time]

        records = []

        for _, row in df.iterrows():
            local_time = row["datetime_utc"].tz_convert(
                "Asia/Ho_Chi_Minh"
            )

            coverage = row.get("coverage_percent")

            records.append({
                "time": local_time.strftime("%d/%m %H:%M"),
                "pm25": round(float(row["pm25_mean"]), 2),
                "coverage_percent": (
                    round(float(coverage), 2)
                    if pd.notna(coverage)
                    else None
                )
            })

        return jsonify({
            "success": True,
            "station_id": str(station_id),
            "station_name": STATIONS[station_id],
            "total_records": len(records),
            "latest_time": latest_time.isoformat(),
            "data_source": "Historical CSV + OpenAQ SQLite",
            "data": records
        })

    except Exception as error:
        app.logger.exception("History API error")

        return jsonify({
            "success": False,
            "message": "Không thể lấy dữ liệu lịch sử.",
            "error": str(error)
        }), 500




# ==================================================
# 11A. API PHÂN TÍCH KHÁM PHÁ DỮ LIỆU LỊCH SỬ (EDA)
# Chỉ sử dụng CSV lịch sử; tuyệt đối không đọc SQLite/VPS.
# ==================================================

@app.route("/api/analysis", methods=["GET"])
def get_historical_analysis():
    try:
        if not os.path.exists(HISTORY_PATH):
            return jsonify({
                "success": False,
                "message": f"Không tìm thấy dữ liệu lịch sử: {HISTORY_PATH}"
            }), 404

        df = pd.read_csv(HISTORY_PATH)
        required = {
            "datetime_utc", "pm25_mean", "station_name", "sensor_id"
        }
        missing = required - set(df.columns)
        if missing:
            return jsonify({
                "success": False,
                "message": f"File dữ liệu thiếu cột: {', '.join(sorted(missing))}"
            }), 500

        df["datetime_utc"] = pd.to_datetime(
            df["datetime_utc"], utc=True, errors="coerce"
        )
        df["pm25_mean"] = pd.to_numeric(
            df["pm25_mean"], errors="coerce"
        )
        df["sensor_id"] = pd.to_numeric(
            df["sensor_id"], errors="coerce"
        )
        df = df.dropna(subset=["datetime_utc", "sensor_id", "station_name"]).copy()
        df["sensor_id"] = df["sensor_id"].astype(int)
        df["datetime_local"] = df["datetime_utc"].dt.tz_convert("Asia/Ho_Chi_Minh")

        # Bộ lọc chỉ tác động trên tập dữ liệu lịch sử cố định.
        station_arg = request.args.get("station_id", "all")
        if station_arg != "all":
            try:
                station_id = int(station_arg)
            except (ValueError, TypeError):
                return jsonify({"success": False, "message": "Mã trạm không hợp lệ."}), 400
            if station_id not in STATIONS:
                return jsonify({"success": False, "message": "Không tìm thấy trạm."}), 400
            df = df[df["sensor_id"] == station_id].copy()

        start_arg = request.args.get("start_date")
        end_arg = request.args.get("end_date")
        if start_arg:
            start = pd.to_datetime(start_arg, errors="coerce")
            if pd.isna(start):
                return jsonify({"success": False, "message": "Ngày bắt đầu không hợp lệ."}), 400
            start = start.tz_localize("Asia/Ho_Chi_Minh") if start.tzinfo is None else start.tz_convert("Asia/Ho_Chi_Minh")
            df = df[df["datetime_local"] >= start]
        if end_arg:
            end = pd.to_datetime(end_arg, errors="coerce")
            if pd.isna(end):
                return jsonify({"success": False, "message": "Ngày kết thúc không hợp lệ."}), 400
            end = end.tz_localize("Asia/Ho_Chi_Minh") if end.tzinfo is None else end.tz_convert("Asia/Ho_Chi_Minh")
            end = end + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
            df = df[df["datetime_local"] <= end]

        df = df.sort_values(["sensor_id", "datetime_local"])
        valid = df.dropna(subset=["pm25_mean"]).copy()
        if df.empty:
            return jsonify({"success": False, "message": "Không có dữ liệu trong phạm vi đã chọn."}), 404

        # Thống kê tổng quan trên các quan sát PM2.5 hợp lệ.
        values = valid["pm25_mean"]
        summary = {
            "total_hours": int(len(df)),
            "valid_hours": int(len(valid)),
            "missing_hours": int(df["pm25_mean"].isna().sum()),
            "station_count": int(df["sensor_id"].nunique()),
            "mean": round(float(values.mean()), 2) if len(values) else None,
            "median": round(float(values.median()), 2) if len(values) else None,
            "min": round(float(values.min()), 2) if len(values) else None,
            "max": round(float(values.max()), 2) if len(values) else None,
            "start_time": df["datetime_local"].min().isoformat(),
            "end_time": df["datetime_local"].max().isoformat()
        }

        # Thống kê mô tả theo trạm.
        stats = []
        for sensor_id, group in valid.groupby("sensor_id"):
            x = group["pm25_mean"]
            q1, q3 = x.quantile(.25), x.quantile(.75)
            iqr = q3 - q1
            outlier_count = int(((x < q1 - 1.5 * iqr) | (x > q3 + 1.5 * iqr)).sum())
            stats.append({
                "station_id": int(sensor_id),
                "station_name": str(group["station_name"].iloc[0]),
                "count": int(x.count()),
                "mean": round(float(x.mean()), 2),
                "median": round(float(x.median()), 2),
                "q1": round(float(q1), 2),
                "q3": round(float(q3), 2),
                "whisker_min": round(float(x[x >= q1 - 1.5 * iqr].min()), 2),
                "whisker_max": round(float(x[x <= q3 + 1.5 * iqr].max()), 2),
                "std": round(float(x.std()), 2) if x.count() > 1 else 0,
                "min": round(float(x.min()), 2),
                "max": round(float(x.max()), 2),
                "outlier_count": outlier_count,
                "outlier_percent": round(outlier_count / len(x) * 100, 2) if len(x) else 0,
                "outlier_values": [
                    round(float(value), 2)
                    for value in x[(x < q1 - 1.5 * iqr) | (x > q3 + 1.5 * iqr)].tolist()
                ]
            })

        # Chuỗi thời gian, gộp theo ngày và theo giờ trong ngày.
        daily = valid.assign(date=valid["datetime_local"].dt.strftime("%Y-%m-%d")).groupby(
            ["date", "station_name"], as_index=False
        )["pm25_mean"].mean()
        daily_data = [
            {"date": str(r.date), "station_name": str(r.station_name), "mean": round(float(r.pm25_mean), 2)}
            for r in daily.itertuples(index=False)
        ]

        hourly = valid.assign(hour=valid["datetime_local"].dt.hour).groupby(
            ["hour", "station_name"], as_index=False
        )["pm25_mean"].mean()
        hourly_data = [
            {"hour": int(r.hour), "station_name": str(r.station_name), "mean": round(float(r.pm25_mean), 2)}
            for r in hourly.itertuples(index=False)
        ]

        # Phân phối theo khoảng giá trị (histogram) cho từng trạm.
        bins = np.arange(0, max(160, int(np.ceil(values.max() / 10) * 10) + 10), 10)
        if len(bins) < 2:
            bins = np.array([0, 10])
        distribution = []
        for sensor_id, group in valid.groupby("sensor_id"):
            counts, edges = np.histogram(group["pm25_mean"], bins=bins)
            distribution.append({
                "station_name": str(group["station_name"].iloc[0]),
                "labels": [f"{int(edges[i])}-{int(edges[i+1])}" for i in range(len(edges)-1)],
                "counts": [int(v) for v in counts]
            })

        # Độ phủ: số khung giờ có giá trị trên tổng khung giờ hiện có trong file.
        coverage = []
        for sensor_id, group in df.groupby("sensor_id"):
            total = len(group)
            observed = int(group["pm25_mean"].notna().sum())
            cov = pd.to_numeric(group.get("coverage_percent"), errors="coerce") if "coverage_percent" in group else pd.Series(dtype=float)
            coverage.append({
                "station_name": str(group["station_name"].iloc[0]),
                "total_hours": int(total),
                "observed_hours": observed,
                "missing_hours": int(total - observed),
                "observation_rate": round(observed / total * 100, 2) if total else 0,
                "average_coverage": round(float(cov.mean()), 2) if len(cov.dropna()) else None
            })

        quality = {
            "total_rows": int(len(df)),
            "valid_pm25": int(df["pm25_mean"].notna().sum()),
            "missing_pm25": int(df["pm25_mean"].isna().sum()),
            "zero_pm25": int((valid["pm25_mean"] == 0).sum()),
            "negative_pm25": int((valid["pm25_mean"] < 0).sum()),
            "duplicate_station_hour": int(df.duplicated(["sensor_id", "datetime_utc"]).sum())
        }

        return jsonify({
            "success": True,
            "source": "Historical CSV: hanoi_pm25_historical_hourly.csv",
            "summary": summary,
            "station_statistics": stats,
            "daily_trend": daily_data,
            "hourly_pattern": hourly_data,
            "distribution": distribution,
            "coverage": coverage,
            "quality": quality
        })

    except Exception as error:
        app.logger.exception("Historical EDA API error")
        return jsonify({
            "success": False,
            "message": "Không thể phân tích dữ liệu lịch sử.",
            "error": str(error)
        }), 500


# ==================================================
# 12. API KẾT QUẢ PHÂN CỤM K-MEANS
# ==================================================

@app.route("/api/clustering", methods=["GET"])
def get_clustering_results():
    """Đọc các kết quả K-Means đã tạo bởi backend/cluster_pm25.py."""
    analysis_dir = os.path.join(BASE_DIR, "data", "processed", "analysis")
    required_files = {
        "clusters": "pm25_kmeans_clusters.csv",
        "summary": "pm25_kmeans_summary.csv",
        "evaluation": "pm25_kmeans_evaluation.csv",
        "hourly": "pm25_kmeans_hourly_percent.csv",
        "station_hourly": "pm25_kmeans_hourly_by_station.csv",
        "station_comparison": "pm25_kmeans_station_comparison.csv"
    }
    missing = [name for name in required_files.values()
               if not os.path.exists(os.path.join(analysis_dir, name))]
    if missing:
        return jsonify({
            "success": False,
            "message": "Chưa có đủ kết quả K-Means. Hãy chạy: python -m backend.cluster_pm25",
            "missing_files": missing
        }), 404

    try:
        def read_csv(key):
            return pd.read_csv(os.path.join(analysis_dir, required_files[key]))

        clusters = read_csv("clusters")
        summary_df = read_csv("summary")
        evaluation_df = read_csv("evaluation")
        hourly_df = read_csv("hourly")
        station_hourly_df = read_csv("station_hourly")
        comparison_df = read_csv("station_comparison")

        # Chuyển qua JSON để chuẩn hóa numpy scalar thành kiểu Python gốc.
        summary_rows = json.loads(summary_df.to_json(orient="records", force_ascii=False))
        evaluation_rows = json.loads(evaluation_df.to_json(orient="records", force_ascii=False))
        comparison_rows = json.loads(comparison_df.to_json(orient="records", force_ascii=False))

        hourly_rows = []
        for hour, row in hourly_df.iterrows():
            hourly_rows.append({
                "hour": int(hour),
                "low": float(row.get("PM2.5 thấp", 0)),
                "medium": float(row.get("PM2.5 trung bình", 0)),
                "high": float(row.get("PM2.5 cao", 0))
            })

        station_hourly_rows = []
        for row in station_hourly_df.to_dict(orient="records"):
            station_hourly_rows.append({
                "station_name": str(row["station_name"]),
                "hour": int(row["hour"]),
                "cluster_id": int(row["cluster_id"]),
                "cluster_name": str(row["cluster_name"]),
                "count": int(row["so_khung_gio"]),
                "percent": float(row["ty_le_phan_tram"])
            })

        valid_count = int(clusters["cluster_id"].notna().sum())
        missing_count = int(clusters["cluster_id"].isna().sum())
        centers = summary_df[["cluster_id", "cluster_name", "pm25_trung_binh"]].to_dict(orient="records")

        return jsonify({
            "success": True,
            "total_hours": int(len(clusters)),
            "valid_hours": valid_count,
            "missing_hours": missing_count,
            "cluster_count": int(summary_df["cluster_id"].nunique()),
            "summary": summary_rows,
            "evaluation": evaluation_rows,
            "hourly_distribution": hourly_rows,
            "station_hourly": station_hourly_rows,
            "station_comparison": comparison_rows,
            "centers": centers
        })
    except Exception as error:
        app.logger.exception("K-Means API error")
        return jsonify({
            "success": False,
            "message": "Không thể đọc kết quả phân cụm K-Means.",
            "error": str(error)
        }), 500


# ==================================================
# 13. API TỰ ĐỘNG LẤY 25 GIỜ DỮ LIỆU LIÊN TIẾP
# ==================================================


@app.route("/api/station-status", methods=["GET"])
def get_station_status():
    try:
        statuses = []
        now = datetime.now(timezone.utc)

        for station_id, station_name in STATIONS.items():
            df = load_live_data(station_id)

            if df.empty:
                statuses.append({
                    "station_id": str(station_id),
                    "station_name": station_name,
                    "can_predict": False,
                    "status": "no_data",
                    "consecutive_hours": 0,
                    "missing_hours": 25,
                    "data_age_hours": None,
                    "message": "Chưa có dữ liệu đo."
                })
                continue

            timestamps = pd.to_datetime(
                df["datetime_utc"], utc=True
            ).sort_values().drop_duplicates()

            latest_time = timestamps.iloc[-1].to_pydatetime()
            age_hours = max(
                0, (now - latest_time).total_seconds() / 3600
            )

            consecutive_hours = 1
            for i in range(len(timestamps) - 1, 0, -1):
                diff = timestamps.iloc[i] - timestamps.iloc[i - 1]
                if diff == pd.Timedelta(hours=1):
                    consecutive_hours += 1
                else:
                    break

            missing_hours = max(0, 25 - consecutive_hours)
            can_predict = consecutive_hours >= 25 and age_hours <= 2

            if age_hours > 2:
                status = "stale"
                message = "Dữ liệu mới nhất đã quá cũ."
            elif consecutive_hours < 25:
                status = "insufficient"
                message = f"Còn thiếu {missing_hours} giờ liên tiếp để dự đoán."
            else:
                status = "ready"
                message = "Đủ dữ liệu để dự đoán."

            statuses.append({
                "station_id": str(station_id),
                "station_name": station_name,
                "can_predict": can_predict,
                "status": status,
                "consecutive_hours": consecutive_hours,
                "missing_hours": missing_hours,
                "latest_time": latest_time.isoformat(),
                "data_age_hours": round(age_hours, 2),
                "message": message
            })

        return jsonify({
            "success": True,
            "stations": statuses
        })

    except Exception as error:
        app.logger.exception("Station status API error")
        return jsonify({
            "success": False,
            "message": "Không thể kiểm tra trạng thái dữ liệu các trạm.",
            "error": str(error)
        }), 500


@app.route("/api/latest-input", methods=["GET"])
def get_latest_input():

    try:
        station_id = int(request.args.get("station_id", ""))

        if station_id not in STATIONS:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy trạm."
            }), 400

        result = get_latest_25_hours(station_id)

        latest_time = result["latest_time"]
        local_time = latest_time.astimezone(
            timezone(timedelta(hours=7))
        )

        timestamps = [
            (
                latest_time - timedelta(hours=24 - i)
            ).isoformat()
            for i in range(25)
        ]

        return jsonify({
            "success": True,
            "station_id": str(station_id),
            "station_name": STATIONS[station_id],
            "values": [
                round(float(value), 2)
                for value in result["values"]
            ],
            "timestamps": timestamps,
            "timestamp": result["timestamp"],
            "latest_time_local": local_time.isoformat(),
            "total_values": 25,
            "data_source": "OpenAQ SQLite",
            "data_age_hours": round(result["age_hours"], 2),
            "message": "Đã lấy đủ 25 giờ dữ liệu OpenAQ liên tiếp."
        })

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 409

    except Exception as error:
        app.logger.exception("Latest input API error")

        return jsonify({
            "success": False,
            "message": "Không thể lấy dữ liệu OpenAQ.",
            "error": str(error)
        }), 500


# ==================================================
# 13. ĐỒNG BỘ DỮ LIỆU LIVE TỪ VPS VỀ SQLITE LOCAL
# ==================================================


def fetch_vps_history(station_id):
    """Đọc dữ liệu lịch sử của một trạm từ API VPS."""
    url = f"{VPS_API_BASE}/history?station_id={station_id}"

    req = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "HanoiAQ-LocalSync/1.0"
        }
    )

    with urlopen(req, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if not payload.get("success"):
        raise ValueError(
            payload.get("message", "VPS không trả dữ liệu lịch sử.")
        )

    latest_raw = payload.get("latest_time")
    if not latest_raw:
        return []

    latest_utc = datetime.fromisoformat(
        latest_raw.replace("Z", "+00:00")
    )

    if latest_utc.tzinfo is None:
        latest_utc = latest_utc.replace(tzinfo=timezone.utc)

    latest_local = latest_utc.astimezone(
        ZoneInfo("Asia/Ho_Chi_Minh")
    )

    rows = []

    for item in payload.get("data", []):
        raw_time = item.get("time", "")

        try:
            # API trả thời gian dạng dd/mm HH:MM
            date_part, hm = raw_time.split()
            day, month = date_part.split("/")

            year = latest_local.year

            # Xử lý dữ liệu đi qua ranh giới năm
            if int(month) > latest_local.month:
                year -= 1

            local_dt = datetime.strptime(
                f"{day}/{month}/{year} {hm}",
                "%d/%m/%Y %H:%M"
            ).replace(
                tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")
            )

            utc_dt = local_dt.astimezone(timezone.utc)

            pm25 = float(item.get("pm25"))

            if pm25 < 0:
                continue

            rows.append((
                int(station_id),
                utc_dt.isoformat(),
                pm25,
                "µg/m³",
                datetime.now(timezone.utc).isoformat()
            ))

        except (ValueError, TypeError, AttributeError):
            continue

    return rows



def upsert_vps_rows(station_id, rows):
    if not rows:
        # Luôn trả về dict để API sync-live có thể truy cập thống nhất.
        latest = None

        if os.path.exists(LIVE_DB_PATH):
            conn = sqlite3.connect(LIVE_DB_PATH, timeout=20)
            try:
                row = conn.execute(
                    "SELECT MAX(datetime_utc) FROM pm25_hourly WHERE sensor_id = ?",
                    (station_id,)
                ).fetchone()
                latest = row[0] if row else None
            finally:
                conn.close()

        return {
            "rows_synced": 0,
            "previous_latest": latest,
            "latest": latest,
            "has_newer_data": False
        }

    os.makedirs(os.path.dirname(LIVE_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(LIVE_DB_PATH, timeout=20)
    try:
        info = conn.execute("PRAGMA table_info(pm25_hourly)").fetchall()
        if not info:
            raise RuntimeError("Không tìm thấy bảng pm25_hourly trong SQLite local.")

        available = {column[1] for column in info}
        required = {"sensor_id", "datetime_utc", "pm25_mean"}
        if not required.issubset(available):
            raise RuntimeError(
                "Cấu trúc pm25_hourly không đúng; thiếu cột: " +
                ", ".join(sorted(required - available))
            )

        before = conn.execute(
            "SELECT MAX(datetime_utc) FROM pm25_hourly WHERE sensor_id = ?",
            (station_id,)
        ).fetchone()[0]

        location_id = STATION_LOCATION_IDS.get(station_id)
        station_name = STATIONS.get(station_id)
        fetched_at = datetime.now(timezone.utc).isoformat()
        inserted = 0

        for sensor, timestamp, value, unit, _ in rows:
            candidate = {
                "sensor_id": sensor,
                "datetime_utc": timestamp,
                "pm25_mean": value,
                "unit": unit,
                "units": unit,
                "fetched_at": fetched_at,
                "location_id": location_id,
                "station_name": station_name,
                "location_name": station_name,
                "pm25": value
            }
            cols = [name for name in candidate if name in available]
            placeholders = ", ".join(["?"] * len(cols))
            col_sql = ", ".join(f'"{name}"' for name in cols)
            values_sql = [candidate[name] for name in cols]
            conn.execute(
                f"INSERT OR REPLACE INTO pm25_hourly ({col_sql}) VALUES ({placeholders})",
                values_sql
            )
            inserted += 1

        conn.commit()
        after = conn.execute(
            "SELECT MAX(datetime_utc) FROM pm25_hourly WHERE sensor_id = ?",
            (station_id,)
        ).fetchone()[0]
        return {"rows_synced": inserted, "previous_latest": before, "latest": after,
                "has_newer_data": bool(after and (before is None or after > before))}
    finally:
        conn.close()


@app.route("/api/sync-live", methods=["POST"])
def sync_live_from_vps():
    """Đồng bộ dữ liệu từ API VPS vào SQLite local; không sửa dữ liệu trên VPS."""

    if os.environ.get("RUNNING_ON_VPS") == "1":
        return jsonify({
            "success": False,
            "message": "VPS không cần đồng bộ dữ liệu ngược về chính nó."
        }), 200

    summaries = []
    changed_ids = []
    errors = []

    for station_id, station_name in STATIONS.items():
        try:
            rows = fetch_vps_history(station_id)
            result = upsert_vps_rows(station_id, rows)
            if result["has_newer_data"]:
                changed_ids.append(str(station_id))
            summaries.append({
                "station_id": str(station_id),
                "station_name": station_name,
                **result
            })
        except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError, sqlite3.Error) as error:
            app.logger.warning("Live sync failed for %s: %s", station_id, error)
            errors.append({"station_id": str(station_id), "message": str(error)})

    return jsonify({
        "success": len(summaries) > 0,
        "changed_station_ids": changed_ids,
        "stations": summaries,
        "errors": errors,
        "message": "Đã đồng bộ dữ liệu từ VPS." if summaries else "Chưa thể đồng bộ dữ liệu từ VPS."
    }), (200 if summaries else 502)


# ==================================================
# 14. API DỰ ĐOÁN PM2.5
# ==================================================

@app.route("/api/predict", methods=["POST"])
def predict():

    try:
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({
                "success": False,
                "message": "Dữ liệu gửi lên không hợp lệ."
            }), 400

        try:
            station_id = int(data.get("station_id"))
        except (ValueError, TypeError):
            return jsonify({
                "success": False,
                "message": "Mã trạm không hợp lệ."
            }), 400

        if station_id not in STATIONS:
            return jsonify({
                "success": False,
                "message": "Không tìm thấy trạm."
            }), 400

        # Server tự lấy dữ liệu mới nhất từ SQLite
        live_data = get_latest_25_hours(station_id)

        values = live_data["values"]
        data_timestamp = live_data["timestamp"]
        target_time = live_data["target_time"]

        # Tạo 15 đặc trưng theo đúng cấu trúc mô hình đã huấn luyện
        features, feature_time = create_features(
            values,
            station_id,
            data_timestamp
        )

        input_df = pd.DataFrame(
            [features],
            columns=FEATURE_COLUMNS
        )

        prediction = float(model.predict(input_df)[0])
        prediction = max(0.0, prediction)

        air_quality = classify_pm25(prediction)

        # Thời gian thực tế server thực hiện dự đoán
        prediction_time = datetime.now(timezone.utc)

        return jsonify({
            "success": True,
            "station_id": str(station_id),
            "station_name": STATIONS[station_id],
            "current_pm25": round(values[-1], 2),
            "predicted_pm25_next_hour": round(prediction, 2),
            "air_quality": air_quality,
            "air_quality_level": air_quality["level"],
            "unit": "µg/m³",
            "measurement_time": data_timestamp,
            "measurement_end_time": (
                live_data["measurement_end_time"].isoformat()
            ),
            "prediction_time": prediction_time.isoformat(),
            "target_time": target_time.isoformat(),
            "data_timestamp": data_timestamp,
            "data_age_hours": round(live_data["age_hours"], 2),
            "data_source": "OpenAQ SQLite",
            "model": "XGBoost Tuned"
        })

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 409

    except Exception as error:
        app.logger.exception("Prediction error")

        return jsonify({
            "success": False,
            "message": "Không thể thực hiện dự đoán.",
            "error": str(error)
        }), 500


# ==================================================
# GIS: DANH SACH DIA DIEM QUAN TRAC TU GEOJSON
# ==================================================

GIS_GEOJSON_PATH = os.path.join(
    BASE_DIR,
    "data",
    "gis",
    "stations.geojson"
)


@app.route("/api/gis/stations", methods=["GET"])
def get_gis_stations():
    """Return OpenAQ station locations as GeoJSON for the GIS frontend."""
    try:
        if not os.path.exists(GIS_GEOJSON_PATH):
            return jsonify({
                "success": False,
                "message": (
                    "Không tìm thấy data/gis/stations.geojson. "
                    "Hãy đặt file GeoJSON vào thư mục data/gis của dự án."
                )
            }), 404

        with open(GIS_GEOJSON_PATH, "r", encoding="utf-8") as geojson_file:
            geojson_data = json.load(geojson_file)

        if geojson_data.get("type") != "FeatureCollection":
            return jsonify({
                "success": False,
                "message": "File GIS không đúng định dạng GeoJSON FeatureCollection."
            }), 500

        features = geojson_data.get("features", [])
        return jsonify({
            "success": True,
            "source": "OpenAQ v3",
            "total": len(features),
            "geojson": geojson_data,
            "note": (
                "Dữ liệu vị trí và metadata trạm; không đại diện cho "
                "nồng độ PM2.5 thời gian thực."
            )
        })

    except (OSError, json.JSONDecodeError) as error:
        app.logger.exception("GIS GeoJSON loading error")
        return jsonify({
            "success": False,
            "message": "Không thể đọc dữ liệu GeoJSON.",
            "error": str(error)
        }), 500


# ==================================================
# GIS: RANH GIOI HANH CHINH CAP XA HA NOI
# ==================================================

GIS_BOUNDARY_PATH = os.path.join(
    BASE_DIR, "data", "gis", "hanoi_wards.geojson"
)


@app.route("/api/gis/boundaries", methods=["GET"])
def get_gis_boundaries():
    """Return Hanoi current commune/ward boundaries as GeoJSON."""
    try:
        if not os.path.exists(GIS_BOUNDARY_PATH):
            return jsonify({
                "success": False,
                "message": (
                    "Chưa có data/gis/hanoi_wards.geojson. "
                    "Hãy chạy tools/download_hanoi_ward_boundaries.py."
                )
            }), 404

        with open(GIS_BOUNDARY_PATH, "r", encoding="utf-8") as boundary_file:
            data = json.load(boundary_file)

        if data.get("type") != "FeatureCollection":
            return jsonify({
                "success": False,
                "message": "Dữ liệu ranh giới không đúng GeoJSON FeatureCollection."
            }), 500

        return jsonify({
            "success": True,
            "source": data.get("source", "TinhThanhPho.com open data"),
            "version": data.get("version", "2026.10.8"),
            "total": len(data.get("features", [])),
            "geojson": data
        })
    except (OSError, json.JSONDecodeError) as error:
        app.logger.exception("GIS boundary loading error")
        return jsonify({
            "success": False,
            "message": "Không thể đọc dữ liệu ranh giới hành chính.",
            "error": str(error)
        }), 500



if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )


# ==================================================
# MODEL EVALUATION: XGBOOST / LSTM / GRU
# ==================================================

MODEL_EVALUATION_DIR = os.path.join(
    BASE_DIR, "results", "deep_learning"
)

CONFUSION_DIR = os.path.join(
    BASE_DIR, "results", "confusion_matrix"
)


@app.route("/api/model-evaluation", methods=["GET"])
def get_model_evaluation():
    try:
        comparison_path = os.path.join(
            MODEL_EVALUATION_DIR, "fair_test_comparison.csv"
        )
        threshold_path = os.path.join(
            CONFUSION_DIR, "threshold_comparison.csv"
        )
        xgb_path = os.path.join(
            BASE_DIR, "results", "tuned_model_test_predictions.csv"
        )
        common_path = os.path.join(
            MODEL_EVALUATION_DIR, "fair_test_predictions.csv"
        )
        config_path = os.path.join(
            CONFUSION_DIR, "threshold_config.json"
        )

        required = [
            comparison_path, threshold_path,
            xgb_path, common_path, config_path
        ]

        missing = [p for p in required if not os.path.isfile(p)]
        if missing:
            return jsonify({
                "success": False,
                "message": "Thiếu file đánh giá: " +
                           ", ".join(os.path.basename(p) for p in missing)
            }), 404

        comparison = pd.read_csv(comparison_path)
        threshold = pd.read_csv(threshold_path)
        xgb_test = pd.read_csv(xgb_path)
        common_test = pd.read_csv(common_path)

        with open(config_path, encoding="utf-8") as f:
            config = json.load(f)

        return jsonify({
            "success": True,
            "independent_xgboost": {
                "samples": int(len(xgb_test)),
                "description": "XGBoost Tuned đánh giá độc lập trên tập Test."
            },
            "common_comparison": {
                "samples": int(len(common_test)),
                "models": comparison.replace(
                    {float("nan"): None}
                ).to_dict(orient="records")
            },
            "threshold_comparison": threshold.replace(
                {float("nan"): None}
            ).to_dict(orient="records"),
            "threshold_config": config,
            "charts": {
                "multiclass": "/api/model-evaluation/chart/multiclass_test_default.png",
                "binary_default": "/api/model-evaluation/chart/binary_test_default.png",
                "binary_optimal": "/api/model-evaluation/chart/binary_test_optimal.png"
            }
        })

    except Exception:
        app.logger.exception("Model evaluation API error")
        return jsonify({
            "success": False,
            "message": "Không thể tải dữ liệu đánh giá mô hình."
        }), 500


@app.route("/api/model-evaluation/chart/<filename>", methods=["GET"])
def get_model_evaluation_chart(filename):
    allowed = {
        "multiclass_test_default.png",
        "binary_test_default.png",
        "binary_test_optimal.png"
    }

    if filename not in allowed:
        return jsonify({
            "success": False,
            "message": "Biểu đồ không hợp lệ."
        }), 404

    return send_from_directory(CONFUSION_DIR, filename)
