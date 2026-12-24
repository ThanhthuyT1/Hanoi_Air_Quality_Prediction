
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt

from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score


# ==================================================
# 1. KHAI BÁO ĐƯỜNG DẪN
# ==================================================

ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    ROOT_DIR
    / "data"
    / "processed"
    / "hanoi_pm25_historical_hourly.csv"
)

OUTPUT_DIR = (
    ROOT_DIR
    / "data"
    / "processed"
    / "analysis"
)

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ==================================================
# 2. ĐỌC DỮ LIỆU EDA
# ==================================================

print("=" * 60)
print("K-MEANS CLUSTERING - PM2.5")
print("=" * 60)

if not INPUT_FILE.exists():
    raise FileNotFoundError(
        f"Không tìm thấy file dữ liệu: {INPUT_FILE}"
    )

df = pd.read_csv(INPUT_FILE)

print(f"\nTổng số dòng dữ liệu: {len(df)}")
print(f"Số cột dữ liệu: {len(df.columns)}")

# Kiểm tra các cột cần thiết
required_columns = [
    "datetime_local",
    "pm25_mean",
    "station_name"
]

for column in required_columns:
    if column not in df.columns:
        raise ValueError(
            f"Không tìm thấy cột bắt buộc: {column}"
        )

# Chuyển PM2.5 về dạng số
df["pm25_mean"] = pd.to_numeric(
    df["pm25_mean"],
    errors="coerce"
)

# Tạo bản sao để lưu kết quả
result = df.copy()

# Xác định các dòng có PM2.5 hợp lệ
valid_mask = result["pm25_mean"].notna()

X = result.loc[
    valid_mask,
    ["pm25_mean"]
]

print(f"Số dòng PM2.5 hợp lệ: {len(X)}")
print(
    f"Số dòng thiếu PM2.5: "
    f"{len(result) - len(X)}"
)


# ==================================================
# 3. ĐÁNH GIÁ SỐ CỤM K
# ==================================================

print("\n[3] ĐÁNH GIÁ SỐ CỤM K")

k_values = range(2, 7)

inertias = []
silhouette_scores = []

for k in k_values:

    model = KMeans(
        n_clusters=k,
        random_state=42,
        n_init=20
    )

    labels = model.fit_predict(X)

    inertia = model.inertia_

    silhouette = silhouette_score(
        X,
        labels
    )

    inertias.append(inertia)
    silhouette_scores.append(silhouette)

    print(
        f"K = {k} | "
        f"Inertia = {inertia:.2f} | "
        f"Silhouette = {silhouette:.4f}"
    )

# Lưu các chỉ số đánh giá để API và dashboard sử dụng
evaluation_df = pd.DataFrame({
    "k": list(k_values),
    "inertia": inertias,
    "silhouette_score": silhouette_scores
})
evaluation_df.to_csv(
    OUTPUT_DIR / "pm25_kmeans_evaluation.csv",
    index=False,
    encoding="utf-8-sig"
)


# ==================================================
# 4. VẼ BIỂU ĐỒ ELBOW
# ==================================================

plt.figure(figsize=(8, 5))

plt.plot(
    list(k_values),
    inertias,
    marker="o"
)

plt.xlabel("Số cụm K")
plt.ylabel("Inertia")
plt.title("Elbow Method - PM2.5 Clustering")

plt.xticks(list(k_values))
plt.grid(alpha=0.3)
plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "kmeans_elbow.png",
    dpi=300
)

plt.close()


# ==================================================
# 5. VẼ BIỂU ĐỒ SILHOUETTE
# ==================================================

plt.figure(figsize=(8, 5))

plt.plot(
    list(k_values),
    silhouette_scores,
    marker="o"
)

plt.xlabel("Số cụm K")
plt.ylabel("Silhouette Score")
plt.title("Silhouette Score - PM2.5 Clustering")

plt.xticks(list(k_values))
plt.grid(alpha=0.3)
plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "kmeans_silhouette.png",
    dpi=300
)

plt.close()


# ==================================================
# 6. HUẤN LUYỆN K-MEANS VỚI K = 3
# ==================================================

print("\n[6] HUẤN LUYỆN K-MEANS")

K = 3

kmeans = KMeans(
    n_clusters=K,
    random_state=42,
    n_init=20
)

raw_labels = kmeans.fit_predict(X)

# Lấy tâm cụm
centers = kmeans.cluster_centers_.flatten()

# Sắp xếp tâm cụm từ thấp đến cao
sorted_cluster_ids = centers.argsort()

# Ánh xạ nhãn cụm theo thứ tự PM2.5 tăng dần
cluster_mapping = {
    old_id: new_id
    for new_id, old_id in enumerate(
        sorted_cluster_ids
    )
}

ordered_labels = pd.Series(
    raw_labels,
    index=X.index
).map(cluster_mapping)

# Gán nhãn cụm vào dữ liệu
result["cluster_id"] = pd.NA

result.loc[
    valid_mask,
    "cluster_id"
] = ordered_labels

# Đặt tên cụm
cluster_names = {
    0: "PM2.5 thấp",
    1: "PM2.5 trung bình",
    2: "PM2.5 cao"
}

result["cluster_name"] = (
    result["cluster_id"]
    .map(cluster_names)
)

result.loc[
    ~valid_mask,
    "cluster_name"
] = "Không phân cụm"

# Tâm cụm sau khi sắp xếp
sorted_centers = sorted(centers)

print("\nTâm các cụm:")

for cluster_id, center in enumerate(sorted_centers):
    print(
        f"Cụm {cluster_id} - "
        f"{cluster_names[cluster_id]}: "
        f"{center:.2f} µg/m³"
    )


# ==================================================
# 7. THỐNG KÊ KẾT QUẢ PHÂN CỤM
# ==================================================

print("\n[7] THỐNG KÊ CÁC CỤM")

summary = (
    result.loc[valid_mask]
    .groupby(
        ["cluster_id", "cluster_name"],
        observed=True
    )["pm25_mean"]
    .agg(
        so_khung_gio="count",
        pm25_trung_binh="mean",
        pm25_min="min",
        pm25_max="max",
        do_lech_chuan="std"
    )
    .reset_index()
)

summary = summary.round(2)

print(summary.to_string(index=False))

# Lưu bảng thống kê
summary.to_csv(
    OUTPUT_DIR / "pm25_kmeans_summary.csv",
    index=False,
    encoding="utf-8-sig"
)


# ==================================================
# 8. VẼ BIỂU ĐỒ PHÂN CỤM THEO THỜI GIAN
# ==================================================

print("\n[8] VẼ BIỂU ĐỒ PHÂN CỤM")

plot_data = result.loc[
    valid_mask
].copy()

plot_data["datetime_local"] = pd.to_datetime(
    plot_data["datetime_local"],
    errors="coerce"
)

plt.figure(figsize=(14, 6))

for cluster_id in range(K):

    group = plot_data[
        plot_data["cluster_id"].astype(int)
        == cluster_id
    ]

    plt.scatter(
        group["datetime_local"],
        group["pm25_mean"],
        label=cluster_names[cluster_id],
        alpha=0.6,
        s=18
    )

plt.xlabel("Thời gian")
plt.ylabel("PM2.5 (µg/m³)")

plt.title(
    "Phân cụm khung giờ theo nồng độ PM2.5 bằng K-Means"
)

plt.legend()
plt.xticks(rotation=30)
plt.grid(alpha=0.2)
plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "pm25_kmeans_timeline.png",
    dpi=300
)

plt.close()


# ==================================================
# 9. PHÂN BỐ CÁC CỤM THEO GIỜ TRONG NGÀY
# ==================================================

print("\n[9] PHÂN BỐ CÁC CỤM THEO GIỜ TRONG NGÀY")

# Chỉ sử dụng những dòng đã được phân cụm
hourly_data = result.loc[valid_mask].copy()

# Chuyển datetime_local về datetime
hourly_data["datetime_local"] = pd.to_datetime(
    hourly_data["datetime_local"],
    errors="coerce"
)

# Trích xuất giờ trong ngày (0-23)
hourly_data["hour"] = (
    hourly_data["datetime_local"].dt.hour
)

# Chuyển cluster_id về số nguyên
hourly_data["cluster_id"] = (
    hourly_data["cluster_id"].astype(int)
)

# Đếm số khung giờ thuộc từng cụm tại mỗi giờ
hourly_counts = pd.crosstab(
    hourly_data["hour"],
    hourly_data["cluster_id"]
)

# Đảm bảo có đủ 24 giờ và 3 cụm
hourly_counts = hourly_counts.reindex(
    index=range(24),
    columns=range(K),
    fill_value=0
)

# Tính tỷ lệ phần trăm của từng cụm tại mỗi giờ
hourly_percent = (
    hourly_counts
    .div(hourly_counts.sum(axis=1).replace(0, 1), axis=0)
    * 100
)

# Đặt tên các cột
hourly_counts.columns = [
    cluster_names[i] for i in range(K)
]

hourly_percent.columns = [
    cluster_names[i] for i in range(K)
]

# In bảng thống kê số lượng
print("\nSố lượng khung giờ theo từng cụm:")

print(hourly_counts.to_string())

# In bảng tỷ lệ
print("\nTỷ lệ phần trăm các cụm theo giờ:")

print(hourly_percent.round(2).to_string())


# Lưu bảng thống kê
hourly_counts.to_csv(
    OUTPUT_DIR / "pm25_kmeans_hourly_counts.csv",
    encoding="utf-8-sig"
)

hourly_percent.to_csv(
    OUTPUT_DIR / "pm25_kmeans_hourly_percent.csv",
    encoding="utf-8-sig"
)


# Vẽ biểu đồ cột chồng 100%
plt.figure(figsize=(14, 7))

hourly_percent.plot(
    kind="bar",
    stacked=True,
    figsize=(14, 7),
    width=0.8
)

plt.xlabel("Giờ trong ngày")
plt.ylabel("Tỷ lệ (%)")

plt.title(
    "Phân bố các cụm PM2.5 theo giờ trong ngày"
)

plt.xticks(
    range(24),
    [f"{h:02d}:00" for h in range(24)],
    rotation=45
)

plt.ylim(0, 100)
plt.legend(
    title="Nhóm PM2.5",
    loc="upper right"
)

plt.grid(
    axis="y",
    alpha=0.3
)

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "pm25_kmeans_hourly_distribution.png",
    dpi=300
)

plt.close()

print(
    "\nĐã lưu biểu đồ: "
    "pm25_kmeans_hourly_distribution.png"
)


# ==================================================
# 10. PHÂN BỐ CÁC CỤM THEO GIỜ TẠI TỪNG TRẠM
# ==================================================

print("\n[10] PHÂN BỐ CỤM THEO GIỜ TẠI TỪNG TRẠM")

# Loại bỏ các bản ghi không có thời gian hợp lệ
station_data = hourly_data.dropna(
    subset=["datetime_local", "station_name"]
).copy()

# Danh sách các trạm
stations = sorted(
    station_data["station_name"].unique()
)

# Danh sách lưu kết quả thống kê
station_hourly_results = []

# Tạo biểu đồ gồm một hàng cho mỗi trạm
fig, axes = plt.subplots(
    nrows=len(stations),
    ncols=1,
    figsize=(15, 5 * len(stations)),
    sharex=True,
    sharey=True
)

# Đảm bảo axes luôn có thể lặp
if len(stations) == 1:
    axes = [axes]

for ax, station in zip(axes, stations):

    # Lọc dữ liệu của từng trạm
    group = station_data[
        station_data["station_name"] == station
    ].copy()

    # Đếm số bản ghi theo giờ và cụm
    counts = pd.crosstab(
        group["datetime_local"].dt.hour,
        group["cluster_id"]
    )

    # Đảm bảo có đủ 24 giờ và 3 cụm
    counts = counts.reindex(
        index=range(24),
        columns=range(K),
        fill_value=0
    )

    # Tính tỷ lệ phần trăm theo từng giờ
    percentages = (
        counts.div(
            counts.sum(axis=1).replace(0, 1),
            axis=0
        ) * 100
    )

    # Đặt tên cột
    counts.columns = [
        cluster_names[i] for i in range(K)
    ]

    percentages.columns = [
        cluster_names[i] for i in range(K)
    ]

    # Lưu kết quả thống kê
    for hour in range(24):

        for cluster_id in range(K):

            station_hourly_results.append({
                "station_name": station,
                "hour": hour,
                "cluster_id": cluster_id,
                "cluster_name": cluster_names[cluster_id],
                "so_khung_gio": int(
                    counts.iloc[hour, cluster_id]
                ),
                "ty_le_phan_tram": round(
                    percentages.iloc[hour, cluster_id],
                    2
                )
            })

    # Vẽ biểu đồ cột chồng 100%
    percentages.plot(
        kind="bar",
        stacked=True,
        ax=ax,
        width=0.8
    )

    ax.set_title(
        f"Phân bố cụm PM2.5 - {station}"
    )

    ax.set_ylabel("Tỷ lệ (%)")
    ax.set_ylim(0, 100)

    ax.grid(
        axis="y",
        alpha=0.3
    )

    ax.set_xticks(range(24))
    ax.set_xticklabels(
        [f"{h:02d}:00" for h in range(24)],
        rotation=45
    )

    ax.legend(
        title="Nhóm PM2.5",
        loc="upper right"
    )

axes[-1].set_xlabel("Giờ trong ngày")

fig.suptitle(
    "Phân bố các cụm PM2.5 theo giờ tại từng trạm quan trắc",
    fontsize=14,
    fontweight="bold"
)

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "pm25_kmeans_hourly_by_station.png",
    dpi=300,
    bbox_inches="tight"
)

plt.close()

# Lưu bảng thống kê chi tiết
station_hourly_df = pd.DataFrame(
    station_hourly_results
)

station_hourly_df.to_csv(
    OUTPUT_DIR / "pm25_kmeans_hourly_by_station.csv",
    index=False,
    encoding="utf-8-sig"
)

print(
    "Đã lưu biểu đồ: "
    "pm25_kmeans_hourly_by_station.png"
)

print(
    "Đã lưu bảng thống kê: "
    "pm25_kmeans_hourly_by_station.csv"
)


# ==================================================
# 11. SO SÁNH TỶ LỆ CỤM PM2.5 CAO GIỮA CÁC TRẠM
# ==================================================

print("\n[11] SO SÁNH TỶ LỆ CỤM PM2.5 CAO GIỮA CÁC TRẠM")

# Chỉ sử dụng các bản ghi đã được phân cụm
comparison_data = result.loc[valid_mask].copy()

# Chuyển cluster_id về số nguyên
comparison_data["cluster_id"] = (
    comparison_data["cluster_id"].astype(int)
)

# Đếm số khung giờ của từng cụm tại mỗi trạm
station_cluster_counts = pd.crosstab(
    comparison_data["station_name"],
    comparison_data["cluster_id"]
)

# Đảm bảo luôn có đủ ba cụm
station_cluster_counts = station_cluster_counts.reindex(
    columns=range(K),
    fill_value=0
)

# Đổi tên các cột
station_cluster_counts.columns = [
    "so_gio_pm25_thap",
    "so_gio_pm25_trung_binh",
    "so_gio_pm25_cao"
]

# Tính tổng số khung giờ hợp lệ của mỗi trạm
station_cluster_counts["tong_so_gio"] = (
    station_cluster_counts.sum(axis=1)
)

# Tính tỷ lệ phần trăm từng cụm
station_cluster_counts["ty_le_pm25_thap"] = (
    station_cluster_counts["so_gio_pm25_thap"]
    / station_cluster_counts["tong_so_gio"] * 100
)

station_cluster_counts["ty_le_pm25_trung_binh"] = (
    station_cluster_counts["so_gio_pm25_trung_binh"]
    / station_cluster_counts["tong_so_gio"] * 100
)

station_cluster_counts["ty_le_pm25_cao"] = (
    station_cluster_counts["so_gio_pm25_cao"]
    / station_cluster_counts["tong_so_gio"] * 100
)

# Làm tròn tỷ lệ
percentage_columns = [
    "ty_le_pm25_thap",
    "ty_le_pm25_trung_binh",
    "ty_le_pm25_cao"
]

station_cluster_counts[percentage_columns] = (
    station_cluster_counts[percentage_columns].round(2)
)

# Sắp xếp theo tỷ lệ cụm PM2.5 cao giảm dần
station_comparison = (
    station_cluster_counts
    .sort_values(
        by="ty_le_pm25_cao",
        ascending=False
    )
    .reset_index()
)

station_comparison = station_comparison.rename(
    columns={"station_name": "tram_quan_trac"}
)

# In kết quả
print("\nBẢNG SO SÁNH TỶ LỆ CÁC CỤM PM2.5")

print(
    station_comparison.to_string(index=False)
)

# Lưu bảng thống kê
station_comparison.to_csv(
    OUTPUT_DIR / "pm25_kmeans_station_comparison.csv",
    index=False,
    encoding="utf-8-sig"
)

# ==================================================
# 12. BIỂU ĐỒ SO SÁNH TỶ LỆ CỤM PM2.5 CAO
# ==================================================

plt.figure(figsize=(11, 6))

bars = plt.bar(
    station_comparison["tram_quan_trac"],
    station_comparison["ty_le_pm25_cao"]
)

# Hiển thị tỷ lệ trên đầu mỗi cột
for bar in bars:
    height = bar.get_height()

    plt.text(
        bar.get_x() + bar.get_width() / 2,
        height + 0.5,
        f"{height:.2f}%",
        ha="center",
        va="bottom"
    )

plt.xlabel("Trạm quan trắc")
plt.ylabel("Tỷ lệ khung giờ PM2.5 cao (%)")

plt.title(
    "So sánh tỷ lệ cụm PM2.5 cao giữa các trạm"
)

plt.xticks(rotation=15, ha="right")
plt.ylim(
    0,
    max(station_comparison["ty_le_pm25_cao"]) + 10
)

plt.grid(
    axis="y",
    alpha=0.3
)

plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "pm25_kmeans_station_high_comparison.png",
    dpi=300,
    bbox_inches="tight"
)

plt.close()

print(
    "\nĐã lưu bảng: "
    "pm25_kmeans_station_comparison.csv"
)

print(
    "Đã lưu biểu đồ: "
    "pm25_kmeans_station_high_comparison.png"
)


# ==================================================
# 10. LƯU KẾT QUẢ PHÂN CỤM
# ==================================================




print("\n[9] LƯU KẾT QUẢ")

output_file = (
    OUTPUT_DIR / "pm25_kmeans_clusters.csv"
)

result.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)

print(f"\nĐã lưu kết quả tại: {output_file}")

print("\nTỔNG KẾT")
print("-" * 40)

print(f"Tổng số dòng ban đầu: {len(result)}")

print(
    f"Số dòng được phân cụm: "
    f"{valid_mask.sum()}"
)

print(
    f"Số dòng không phân cụm: "
    f"{(~valid_mask).sum()}"
)

print(f"Số cụm: {K}")

print("\nHOÀN THÀNH PHÂN CỤM K-MEANS!")

