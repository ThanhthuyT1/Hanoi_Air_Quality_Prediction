
import os
import math
import joblib
import numpy as np
import pandas as pd
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, request, jsonify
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

    if target_time <= now:
        raise ValueError(
            "Giờ cần dự đoán đã qua. "
            "Vui lòng chờ dữ liệu đo mới từ OpenAQ."
        )

    values = latest_25["pm25_mean"].astype(float).tolist()

    return {
        "values": values,
        "timestamp": latest_time.isoformat(),
        "latest_time": latest_time,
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

    for station_id, station_name in STATIONS.items():

        stations.append({
            "station_id": str(station_id),
            "station_name": station_name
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
# 12. API TỰ ĐỘNG LẤY 25 GIỜ DỮ LIỆU LIÊN TIẾP
# ==================================================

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
# 13. API DỰ ĐOÁN PM2.5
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


if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
