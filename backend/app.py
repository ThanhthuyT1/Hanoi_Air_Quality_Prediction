
import os
import math
import joblib
import numpy as np
import pandas as pd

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

        station_id = request.args.get(
            "station_id",
            "13502151"
        )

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

        df = load_history_data()

        df = df[
            df["sensor_id"] == station_id
        ].copy()

        df = df.sort_values("datetime_utc")

        if df.empty:
            return jsonify({
                "success": True,
                "station_id": str(station_id),
                "station_name": STATIONS[station_id],
                "total_records": 0,
                "data": []
            })

        # Lấy 168 giờ gần nhất tính từ thời điểm cuối file
        latest_time = df["datetime_utc"].max()

        start_time = latest_time - timedelta(hours=168)

        df = df[
            df["datetime_utc"] >= start_time
        ]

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
            "data_source": "Historical CSV",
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

        station_id = request.args.get("station_id", "")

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

        df = load_history_data()

        df = df[
            df["sensor_id"] == station_id
        ].copy()

        df = df.sort_values("datetime_utc")

        if df.empty:
            return jsonify({
                "success": False,
                "message": "Trạm chưa có dữ liệu."
            }), 404

        # Tìm chuỗi giờ liên tiếp tính từ bản ghi mới nhất
        continuous_rows = [df.iloc[-1]]

        for i in range(len(df) - 1, 0, -1):

            current_time = df.iloc[i]["datetime_utc"]
            previous_time = df.iloc[i - 1]["datetime_utc"]

            if current_time - previous_time == pd.Timedelta(hours=1):
                continuous_rows.append(df.iloc[i - 1])
            else:
                break

        continuous_rows.reverse()

        if len(continuous_rows) < 25:

            return jsonify({
                "success": False,
                "message": (
                    "Không có đủ 25 giờ liên tiếp gần nhất. "
                    "Dữ liệu có khoảng trống theo thời gian."
                ),
                "available_consecutive_hours": len(continuous_rows)
            }), 400

        latest_25 = continuous_rows[-25:]

        values = [
            round(float(row["pm25_mean"]), 2)
            for row in latest_25
        ]

        timestamps = [
            row["datetime_utc"].isoformat()
            for row in latest_25
        ]

        latest_time = latest_25[-1]["datetime_utc"]

        local_time = latest_time.tz_convert(
            "Asia/Ho_Chi_Minh"
        )

        return jsonify({

            "success": True,

            "station_id": str(station_id),

            "station_name": STATIONS[station_id],

            "values": values,

            "timestamps": timestamps,

            "timestamp": latest_time.isoformat(),

            "latest_time_local": local_time.isoformat(),

            "total_values": len(values),

            "data_source": "Historical CSV",

            "message": "Đã lấy đủ 25 giờ dữ liệu liên tiếp."

        })

    except Exception as error:

        app.logger.exception("Latest input API error")

        return jsonify({
            "success": False,
            "message": "Không thể lấy dữ liệu tự động.",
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

        station_id = data.get("station_id")
        values = data.get("values")
        timestamp = data.get("timestamp")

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

        if not isinstance(values, list) or len(values) != 25:
            return jsonify({
                "success": False,
                "message": (
                    "Cần cung cấp đúng 25 giá trị PM2.5 "
                    "theo thứ tự từ cũ nhất đến mới nhất."
                )
            }), 400

        try:
            values = [
                float(value) for value in values
            ]
        except (ValueError, TypeError):
            return jsonify({
                "success": False,
                "message": "Giá trị PM2.5 phải là số."
            }), 400

        if not all(np.isfinite(value) for value in values):
            return jsonify({
                "success": False,
                "message": "Dữ liệu chứa giá trị không hợp lệ."
            }), 400

        if any(value < 0 for value in values):
            return jsonify({
                "success": False,
                "message": "PM2.5 không được nhỏ hơn 0."
            }), 400

        features, current_time = create_features(
            values,
            station_id,
            timestamp
        )

        input_df = pd.DataFrame(
            [features],
            columns=FEATURE_COLUMNS
        )

        prediction = float(
            model.predict(input_df)[0]
        )

        prediction = max(0.0, prediction)

        air_quality = classify_pm25(prediction)

        target_time = current_time + timedelta(hours=1)

        return jsonify({

            "success": True,

            "station_id": str(station_id),

            "station_name": STATIONS[station_id],

            "current_pm25": round(values[-1], 2),

            "predicted_pm25_next_hour": round(prediction, 2),

            "air_quality": air_quality,

            "air_quality_level": air_quality["level"],

            "unit": "µg/m³",

            "prediction_time": current_time.isoformat(),

            "target_time": target_time.isoformat(),

            "model": "XGBoost Tuned",

            "data_timestamp": current_time.isoformat()

        })

    except Exception as error:

        app.logger.exception("Prediction error")

        return jsonify({
            "success": False,
            "message": "Không thể thực hiện dự đoán.",
            "error": str(error)
        }), 500


# ==================================================
# 14. CHẠY SERVER
# ==================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
