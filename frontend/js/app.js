
// ==================================================
// 1. CẤU HÌNH
// ==================================================

const API_URL = window.location.port === "5500" ? "http://127.0.0.1:5000/api" : "/api";

let pm25Chart = null;
let selectedInputTimestamp = null;
let edaCharts = {};
let kmeansCharts = {};
let kmeansPayload = null;


// ==================================================
// 2. KHỞI TẠO WEBSITE
// ==================================================

document.addEventListener("DOMContentLoaded", async () => {

    showCurrentDate();

    initializeChart();
    setupHistoricalEDA();

    setupPrediction();

    setupNavigation();

    if (typeof initializeGISMap === "function") {
        initializeGISMap();
    }

    await loadStations();

    await loadModelEvaluation();

    // Đồng bộ dữ liệu live định kỳ từ VPS về SQLite local
    syncLiveDataFromVPS();
    setInterval(syncLiveDataFromVPS, 60 * 1000);

});


// ==================================================
// 3. HIỂN THỊ NGÀY HIỆN TẠI
// ==================================================

function showCurrentDate() {

    const dateElement = document.getElementById("currentDate");

    if (!dateElement) return;

    dateElement.textContent = new Date().toLocaleDateString(
        "vi-VN",
        {
            weekday: "long",
            day: "2-digit",
            month: "2-digit",
            year: "numeric"
        }
    );

}


// ==================================================
// 4. LẤY DANH SÁCH TRẠM
// ==================================================


async function loadStations() {

    const stationSelect = document.getElementById("stationSelect");

    if (!stationSelect) return;

    try {

        const response = await fetch(`${API_URL}/stations`);
        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(
                result.message || "Không thể tải danh sách trạm."
            );
        }

        // Lấy trạng thái dữ liệu thực tế từ API mới
        const statusResponse = await fetch(`${API_URL}/station-status`);
        const statusResult = await statusResponse.json();

        const stationsMap = new Map();

        if (statusResponse.ok && statusResult.success) {
            statusResult.stations.forEach(item => {
                const labels = {
                    ready: "Sẵn sàng dự đoán",
                    insufficient: "Chưa đủ dữ liệu liên tiếp",
                    stale: "Dữ liệu đã cũ",
                    no_data: "Chưa có dữ liệu"
                };

                const classes = {
                    ready: "fresh",
                    insufficient: "waiting",
                    stale: "stale",
                    no_data: "no_data"
                };

                stationsMap.set(String(item.station_id), {
                    ...item,
                    status: classes[item.status] || "unknown",
                    status_label: labels[item.status] || "Không xác định",
                    status_message: item.message,
                    age_hours: item.data_age_hours
                });
            });
        }

        // Tải danh sách trạm vào dropdown
        stationSelect.innerHTML = "";

        result.stations.forEach(station => {

            const option = document.createElement("option");

            option.value = station.station_id;
            option.textContent = station.station_name;

            stationSelect.appendChild(option);

        });

        // Cập nhật trạng thái trạm đang được chọn
        function updateStationStatus() {

            const station = stationsMap.get(
                String(stationSelect.value)
            );

            const statusLabel = document.getElementById(
                "stationStatusLabel"
            );

            const statusInfo = document.getElementById(
                "stationStatusInfo"
            );

            if (!station || !statusLabel || !statusInfo) {
                return;
            }

            statusLabel.textContent = station.status_label;

            const statusBox = document.getElementById(
                "stationStatus"
            );

            if (statusBox) {
                const statusClasses = {
                    fresh: "status-fresh",
                    waiting: "status-waiting",
                    stale: "status-stale",
                    no_data: "status-no-data",
                    unknown: "status-unknown"
                };

                statusBox.className = "station-status-panel mt-3";
                statusBox.classList.add(
                    statusClasses[station.status] || "status-unknown"
                );
            }

            if (station.latest_time && station.age_hours !== null) {

                statusInfo.textContent =
                    `${station.status_message} ` +
                    `Thời điểm kết thúc khoảng đo: ${
                        formatDateTime(
                            new Date(
                                new Date(station.latest_time).getTime()
                                + 60 * 60 * 1000
                            ).toISOString()
                        )
                    }. ` +
                    `Đã qua ${station.age_hours.toFixed(2)} giờ.`;

            } else {

                statusInfo.textContent = station.status_message;

            }
        }

        // Hiển thị trạng thái của trạm mặc định
        updateStationStatus();

        // Xử lý khi người dùng chuyển trạm
        stationSelect.addEventListener("change", () => {

            // Không giữ thời gian và giá trị của trạm cũ
            selectedInputTimestamp = null;

            const input = document.getElementById("pm25Input");

            if (input) {
                input.value = "";
            }

            // Ẩn kết quả dự đoán của trạm trước
            const resultBox = document.getElementById(
                "predictionResult"
            );

            if (resultBox) {
                resultBox.classList.add("d-none");
            }

            // Xóa nội dung dự đoán cũ
            const resultValue = document.getElementById(
                "predictedValue"
            );

            if (resultValue) {
                resultValue.textContent = "--";
            }

            const resultInfo = document.getElementById(
                "predictionInfo"
            );

            if (resultInfo) {
                resultInfo.innerHTML = "";
            }

            // Cập nhật trạng thái của trạm mới
            updateStationStatus();

            // Tải dữ liệu lịch sử của trạm mới
            loadHistory();

        });

        console.log("Đã tải danh sách trạm:", result.stations);

        await loadHistory();

    } catch (error) {

        console.error("Lỗi tải danh sách trạm:", error);

        showNotification(error.message);

    }
}



// ==================================================
// 5. KHỞI TẠO BIỂU ĐỒ
// ==================================================

function initializeChart() {

    const canvas = document.getElementById("pm25Chart");

    if (!canvas) return;

    pm25Chart = new Chart(canvas, {

        type: "line",

        data: {

            labels: [],

            datasets: [{

                label: "PM2.5 (µg/m³)",

                data: [],

                borderColor: "#2563eb",

                backgroundColor: "rgba(37, 99, 235, 0.10)",

                borderWidth: 2,

                fill: true,

                tension: 0.3,

                pointRadius: 2,

                pointHoverRadius: 5

            }]

        },

        options: {

            responsive: true,

            maintainAspectRatio: false,

            interaction: {
                intersect: false,
                mode: "index"
            },

            plugins: {

                legend: {
                    display: true,
                    position: "top"
                },

                tooltip: {

                    callbacks: {

                        label: function(context) {
                            return `PM2.5: ${context.parsed.y} µg/m³`;
                        }

                    }

                }

            },

            scales: {

                y: {

                    beginAtZero: true,

                    title: {
                        display: true,
                        text: "PM2.5 (µg/m³)"
                    }

                },

                x: {

                    title: {
                        display: true,
                        text: "Thời gian (giờ Việt Nam)"
                    }

                }

            }

        }

    });

}




// ==================================================
// 5A. PHÂN TÍCH KHÁM PHÁ DỮ LIỆU LỊCH SỬ (EDA)
// API riêng chỉ đọc historical CSV, không lấy dữ liệu live.
// ==================================================

const EDA_COLORS = ["#2563eb", "#f59e0b", "#16a34a", "#9333ea", "#0891b2"];

function setupHistoricalEDA() {
    // EDA sử dụng cố định toàn bộ dữ liệu lịch sử của cả 3 trạm.
    loadHistoricalEDA();
    loadKMeansAnalysis();
}

async function loadHistoricalEDA() {
    const errorBox = document.getElementById("edaError");

    try {
        if (errorBox) errorBox.classList.add("d-none");
        const response = await fetch(`${API_URL}/analysis`);
        const rawResult = await response.json();
        const result = normalizeHistoricalEDAResponse(rawResult);
        if (!response.ok || !result.success) {
            throw new Error(result.message || "Không thể tải dữ liệu EDA.");
        }

        renderEDASummary(result.summary);
        renderEDACharts(result);
        renderEDABoxplot(result.station_statistics || []);
        renderEDAStatistics(result.station_statistics || []);
        renderEDAQuality(result.quality || {});
        renderEDAInsights(result);
        renderEDAConclusion(result);

        const period = document.getElementById("edaDataPeriod");
        period.textContent =
            `Phân tích cố định | Historical CSV | ${formatEDADate(result.summary.start_time)} – ` +
            `${formatEDADate(result.summary.end_time)} | ${result.summary.station_count} trạm`;
    } catch (error) {
        if (errorBox) {
            errorBox.textContent = error.message;
            errorBox.classList.remove("d-none");
        }
        console.error("Lỗi tải EDA:", error);
    }
}


// Chuẩn hóa phản hồi API EDA hiện tại sang tên trường thống nhất mà giao diện sử dụng.
// API đang trả về một số khóa tiếng Việt (ví dụ: "bản tóm tắt", "thống kê trạm").
function normalizeHistoricalEDAResponse(raw) {
    const pick = (obj, ...keys) => {
        for (const key of keys) {
            if (obj && obj[key] !== undefined && obj[key] !== null) return obj[key];
        }
        return undefined;
    };
    const numberOrNull = value => {
        if (value === undefined || value === null || value === "") return null;
        const parsed = Number(value);
        return Number.isFinite(parsed) ? parsed : null;
    };
    const stationName = item => pick(item, "station_name", "Tên_trạm", "tên_trạm", "trạm");
    const rawSummary = pick(raw, "summary", "bản tóm tắt") || {};
    const rawStats = pick(raw, "station_statistics", "thống kê trạm") || [];
    const rawCoverage = pick(raw, "coverage", "phạm vi phủ sóng") || [];
    const rawDaily = pick(raw, "daily_trend", "xu hướng hàng ngày") || [];
    const rawDistribution = pick(raw, "distribution", "phân bổ") || [];
    const rawHourly = pick(raw, "hourly_pattern", "mẫu theo giờ") || [];
    const rawQuality = pick(raw, "quality", "chất lượng") || {};

    return {
        success: Boolean(pick(raw, "success", "Thành công", "thành công")),
        message: pick(raw, "message", "thông báo", "Thông báo") || "",
        source: pick(raw, "source", "Nguồn"),
        summary: {
            start_time: pick(rawSummary, "start_time", "thời_gian_bắt_đầu"),
            end_time: pick(rawSummary, "end_time", "thời_gian_kết_thúc"),
            total_hours: numberOrNull(pick(rawSummary, "total_hours", "tổng_giờ")),
            valid_hours: numberOrNull(pick(rawSummary, "valid_hours", "valid_hours")),
            missing_hours: numberOrNull(pick(rawSummary, "missing_hours", "missing_hours")),
            station_count: numberOrNull(pick(rawSummary, "station_count", "station_count")),
            mean: numberOrNull(pick(rawSummary, "mean", "Trung bình")),
            median: numberOrNull(pick(rawSummary, "median", "Trung vị")),
            max: numberOrNull(pick(rawSummary, "max", "tối đa"))
        },
        station_statistics: rawStats.map(item => ({
            station_id: pick(item, "station_id"),
            station_name: stationName(item),
            count: numberOrNull(pick(item, "count", "số lượng")),
            mean: numberOrNull(pick(item, "mean", "Trung bình")),
            median: numberOrNull(pick(item, "median", "Trung vị")),
            q1: numberOrNull(pick(item, "q1")),
            q3: numberOrNull(pick(item, "q3")),
            whisker_min: numberOrNull(pick(item, "whisker_min")),
            whisker_max: numberOrNull(pick(item, "whisker_max")),
            std: numberOrNull(pick(item, "std", "chuẩn")),
            min: numberOrNull(pick(item, "min", "phút")),
            max: numberOrNull(pick(item, "max", "tối đa")),
            outlier_count: numberOrNull(pick(item, "outlier_count")),
            outlier_percent: numberOrNull(pick(item, "outlier_percent")),
            outlier_values: pick(item, "outlier_values") || []
        })),
        coverage: rawCoverage.map(item => ({
            station_name: stationName(item),
            total_hours: numberOrNull(pick(item, "total_hours", "tổng_giờ")),
            observed_hours: numberOrNull(pick(item, "observed_hours", "số giờ quan sát được")),
            missing_hours: numberOrNull(pick(item, "missing_hours")),
            observation_rate: numberOrNull(pick(item, "observation_rate", "tỷ lệ quan sát")),
            average_coverage: numberOrNull(pick(item, "average_coverage", "Độ phủ trung bình", "độ phủ trung bình"))
        })),
        daily_trend: rawDaily.map(item => ({
            date: pick(item, "date", "ngày"),
            mean: numberOrNull(pick(item, "mean", "Trung bình")),
            station_name: stationName(item)
        })),
        hourly_pattern: rawHourly.map(item => ({
            hour: numberOrNull(pick(item, "hour", "giờ")),
            mean: numberOrNull(pick(item, "mean", "Trung bình")),
            station_name: stationName(item)
        })),
        distribution: rawDistribution.map(item => ({
            labels: pick(item, "labels", "nhãn") || [],
            counts: pick(item, "counts", "số lượng") || [],
            station_name: stationName(item)
        })),
        quality: {
            total_rows: numberOrNull(pick(rawQuality, "total_rows", "tổng số hàng")),
            valid_pm25: numberOrNull(pick(rawQuality, "valid_pm25")),
            missing_pm25: numberOrNull(pick(rawQuality, "missing_pm25")),
            duplicate_station_hour: numberOrNull(pick(rawQuality, "duplicate_station_hour")),
            zero_pm25: numberOrNull(pick(rawQuality, "zero_pm25")),
            negative_pm25: numberOrNull(pick(rawQuality, "negative_pm25"))
        }
    };
}

function formatEDADate(value) {
    if (!value) return "--";
    const date = new Date(value);
    return date.toLocaleString("vi-VN", {
        day: "2-digit", month: "2-digit", year: "numeric",
        hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh"
    });
}

function setEDAText(id, value) {
    const element = document.getElementById(id);
    if (element) element.textContent = value;
}

function renderEDASummary(summary) {
    setEDAText("edaTotalHours", Number(summary.total_hours || 0).toLocaleString("vi-VN"));
    setEDAText("edaValidHours", Number(summary.valid_hours || 0).toLocaleString("vi-VN"));
    setEDAText("edaMissingHours", Number(summary.missing_hours || 0).toLocaleString("vi-VN"));
    setEDAText("edaMean", summary.mean ?? "--");
    setEDAText("edaMedian", summary.median ?? "--");
    setEDAText("edaMax", summary.max ?? "--");
}

function destroyEDAChart(key) {
    if (edaCharts[key]) {
        edaCharts[key].destroy();
        delete edaCharts[key];
    }
}

function createEDAChart(key, canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    destroyEDAChart(key);
    edaCharts[key] = new Chart(canvas, config);
}

function renderEDACharts(result) {
    const stats = result.station_statistics || [];
    const stationLabels = stats.map(item => item.station_name);

    createEDAChart("station", "edaStationChart", {
        type: "bar",
        data: {
            labels: stationLabels,
            datasets: [
                { label: "Trung bình", data: stats.map(x => x.mean), backgroundColor: "#2563eb" },
                { label: "Trung vị", data: stats.map(x => x.median), backgroundColor: "#16a34a" },
                { label: "Độ lệch chuẩn", data: stats.map(x => x.std), backgroundColor: "#f59e0b" }
            ]
        },
        options: edaChartOptions("PM2.5 (µg/m³)")
    });

    const daily = result.daily_trend || [];
    const dates = [...new Set(daily.map(x => x.date))].sort();
    const dailyStations = [...new Set(daily.map(x => x.station_name))];
    createEDAChart("daily", "edaDailyChart", {
        type: "line",
        data: {
            labels: dates,
            datasets: dailyStations.map((name, index) => ({
                label: name,
                data: dates.map(date => daily.find(x => x.date === date && x.station_name === name)?.mean ?? null),
                borderColor: EDA_COLORS[index % EDA_COLORS.length],
                backgroundColor: EDA_COLORS[index % EDA_COLORS.length],
                spanGaps: false, tension: 0.25, pointRadius: 2
            }))
        },
        options: edaChartOptions("PM2.5 trung bình (µg/m³)")
    });

    const hourly = result.hourly_pattern || [];
    const hours = Array.from({ length: 24 }, (_, i) => `${String(i).padStart(2, "0")}:00`);
    const hourlyStations = [...new Set(hourly.map(x => x.station_name))];
    createEDAChart("hourly", "edaHourlyChart", {
        type: "line",
        data: {
            labels: hours,
            datasets: hourlyStations.map((name, index) => ({
                label: name,
                data: hours.map((_, hour) => hourly.find(x => x.hour === hour && x.station_name === name)?.mean ?? null),
                borderColor: EDA_COLORS[index % EDA_COLORS.length],
                backgroundColor: EDA_COLORS[index % EDA_COLORS.length],
                tension: 0.3, pointRadius: 2, spanGaps: false
            }))
        },
        options: edaChartOptions("PM2.5 trung bình (µg/m³)")
    });

    const distributions = result.distribution || [];
    const bins = distributions[0]?.labels || [];
    createEDAChart("distribution", "edaDistributionChart", {
        type: "bar",
        data: {
            labels: bins,
            datasets: distributions.map((item, index) => ({
                label: item.station_name,
                data: item.counts,
                backgroundColor: EDA_COLORS[index % EDA_COLORS.length],
                borderRadius: 3
            }))
        },
        options: {
            ...edaChartOptions("Số khung giờ"),
            scales: {
                x: { title: { display: true, text: "Khoảng PM2.5 (µg/m³)" } },
                y: { beginAtZero: true, title: { display: true, text: "Số khung giờ" } }
            }
        }
    });

    const coverage = result.coverage || [];

createEDAChart("coverage", "edaCoverageChart", {
    type: "bar",
    data: {
        labels: coverage.map(x => x.station_name),
        datasets: [
            {
                label: "Tỷ lệ khung giờ có dữ liệu (%)",
                data: coverage.map(x => x.observation_rate),
                backgroundColor: "#0d9488",
                borderRadius: 4
            },
            {
                label: "Độ phủ phép đo trung bình (%)",
                data: coverage.map(x => x.average_coverage),
                backgroundColor: "#f59e0b",
                borderRadius: 4
            }
        ]
    },
    options: {
        ...edaChartOptions("Tỷ lệ (%)"),
        scales: {
            y: {
                beginAtZero: true,
                max: 100,
                title: {
                    display: true,
                    text: "Tỷ lệ (%)"
                }
            }
        }
    }
});

    renderEDABoxplot(stats);
}



function renderEDABoxplot(stats) {
    const host = document.getElementById("edaBoxplot");
    if (!host) return;
    const rows = stats.filter(x =>
        [x.min, x.max, x.q1, x.median, x.q3, x.whisker_min, x.whisker_max].every(v => Number.isFinite(Number(v)))
    );
    if (!rows.length) {
        host.innerHTML = '<p class="text-muted">Chưa có đủ thống kê tứ phân vị để vẽ boxplot. Hãy khởi động lại Flask để API trả về Q1 và Q3.</p>';
        return;
    }
    const width = 920, left = 190, right = 30, top = 28, rowGap = 76, bottom = 48;
    const height = top + rows.length * rowGap + bottom;
    const maxValue = Math.max(...rows.map(x => Number(x.max)));
    const axisMax = Math.max(10, Math.ceil(maxValue / 10) * 10);
    const plotWidth = width - left - right;
    const scaleX = value => left + (Number(value) / axisMax) * plotWidth;
    const colors = ["#2563eb", "#f59e0b", "#16a34a"];
    const ticks = [];
    for (let v = 0; v <= axisMax; v += 20) ticks.push(v);
    if (ticks[ticks.length - 1] !== axisMax) ticks.push(axisMax);
    let svg = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Boxplot PM2.5 cho các trạm" xmlns="http://www.w3.org/2000/svg">`;
    ticks.forEach(v => {
        const x = scaleX(v);
        svg += `<line x1="${x}" y1="${top - 8}" x2="${x}" y2="${height - bottom + 2}" stroke="#e2e8f0" stroke-width="1"/>`;
        svg += `<text x="${x}" y="${height - 18}" text-anchor="middle" fill="#64748b" font-size="12">${v}</text>`;
    });
    rows.forEach((item, index) => {
        const y = top + index * rowGap + 28, color = colors[index % colors.length];
        const xMin = scaleX(item.whisker_min), xMax = scaleX(item.whisker_max);
        const xQ1 = scaleX(item.q1), xQ3 = scaleX(item.q3), xMed = scaleX(item.median);
        svg += `<text x="${left - 14}" y="${y + 4}" text-anchor="end" fill="#334155" font-size="13">${escapeHTML(item.station_name)}</text>`;
        svg += `<line x1="${xMin}" y1="${y}" x2="${xMax}" y2="${y}" stroke="${color}" stroke-width="2"/>`;
        svg += `<line x1="${xMin}" y1="${y - 10}" x2="${xMin}" y2="${y + 10}" stroke="${color}" stroke-width="2"/>`;
        svg += `<line x1="${xMax}" y1="${y - 10}" x2="${xMax}" y2="${y + 10}" stroke="${color}" stroke-width="2"/>`;
        svg += `<rect x="${xQ1}" y="${y - 17}" width="${Math.max(1, xQ3 - xQ1)}" height="34" rx="3" fill="${color}" fill-opacity=".22" stroke="${color}" stroke-width="2"/>`;
        svg += `<line x1="${xMed}" y1="${y - 17}" x2="${xMed}" y2="${y + 17}" stroke="${color}" stroke-width="3"/>`;
        (item.outlier_values || []).forEach(value => {
            const xOutlier = scaleX(value);
            svg += `<circle cx="${xOutlier}" cy="${y}" r="4" fill="${color}" stroke="#ffffff" stroke-width="1"><title>Ngoại lệ: ${Number(value).toFixed(2)} µg/m³</title></circle>`;
        });
        svg += `<text x="${xMed}" y="${y - 23}" text-anchor="middle" fill="#334155" font-size="11">${Number(item.median).toFixed(1)}</text>`;
    });
    svg += `<text x="${left + plotWidth / 2}" y="${height - 2}" text-anchor="middle" fill="#64748b" font-size="12">PM2.5 (µg/m³)</text></svg>`;
    host.innerHTML = svg;
}

function renderEDAConclusion(result) {
    const host = document.getElementById("edaConclusionContent");
    if (!host) return;

    const stats = [...(result.station_statistics || [])]
        .filter(item => Number.isFinite(Number(item.mean)))
        .sort((a, b) => Number(b.mean) - Number(a.mean));
    const summary = result.summary || {};
    const coverage = [...(result.coverage || [])];
    const hourly = [...(result.hourly_pattern || [])]
        .filter(item => Number.isFinite(Number(item.mean)));

    if (!stats.length) {
        host.innerHTML = "<p>Không đủ dữ liệu PM2.5 hợp lệ để tổng hợp kết luận.</p>";
        return;
    }

    const fmt = value => Number(value).toLocaleString("vi-VN", {
        maximumFractionDigits: 2,
        minimumFractionDigits: 2
    });
    const fmtInt = value => Number(value || 0).toLocaleString("vi-VN");
    const paragraphs = [];

    // 1. Mức PM2.5 tổng thể của tập dữ liệu lịch sử cố định.
    if (Number.isFinite(Number(summary.mean))) {
        paragraphs.push(
            `Trên toàn bộ dữ liệu lịch sử của ${fmtInt(summary.station_count)} trạm, ` +
            `PM2.5 trung bình đạt ${fmt(summary.mean)} µg/m³, trung vị ${fmt(summary.median)} µg/m³ ` +
            `và giá trị lớn nhất ${fmt(summary.max)} µg/m³.`
        );
    }

    // 2. So sánh vị trí có nồng độ trung bình cao/thấp nhất.
    const highest = stats[0];
    const lowest = stats[stats.length - 1];
    if (stats.length >= 2) {
        const difference = Number(highest.mean) - Number(lowest.mean);
        const percent = Number(lowest.mean) > 0 ? difference / Number(lowest.mean) * 100 : null;
        paragraphs.push(
            `${highest.station_name} có PM2.5 trung bình cao nhất (${fmt(highest.mean)} µg/m³), ` +
            `trong khi ${lowest.station_name} thấp nhất (${fmt(lowest.mean)} µg/m³). ` +
            `Chênh lệch giữa hai trạm là ${fmt(difference)} µg/m³` +
            (percent !== null ? ` (khoảng ${fmt(percent)}% so với trạm thấp nhất).` : ".")
        );
    } else {
        paragraphs.push(
            `Trạm ${highest.station_name} có PM2.5 trung bình ${fmt(highest.mean)} µg/m³ ` +
            `trong tập dữ liệu được phân tích.`
        );
    }

    // 3. Mức độ biến động theo độ lệch chuẩn.
    const mostVariable = [...stats].sort(
        (a, b) => Number(b.std || 0) - Number(a.std || 0)
    )[0];
    paragraphs.push(
        `${mostVariable.station_name} có độ lệch chuẩn lớn nhất (${fmt(mostVariable.std || 0)} µg/m³), ` +
        `cho thấy các giá trị PM2.5 tại trạm này phân tán quanh mức trung bình rộng hơn trong giai đoạn nghiên cứu.`
    );

    // 4. Đỉnh trung bình theo giờ trong ngày, không nhầm với một phép đo riêng lẻ.
    if (hourly.length) {
        const peak = [...hourly].sort((a, b) => Number(b.mean) - Number(a.mean))[0];
        paragraphs.push(
            `Mức trung bình theo giờ trong ngày cao nhất được ghi nhận ở khoảng ` +
            `${String(peak.hour).padStart(2, "0")}:00 tại ${peak.station_name} ` +
            `(${fmt(peak.mean)} µg/m³). Đây là trung bình của các quan sát cùng giờ trong giai đoạn nghiên cứu, ` +
            `không phải một lần đo đơn lẻ.`
        );
    }

    // 5. Ngoại lệ IQR: chỉ đánh dấu để khảo sát, không tự ý loại bỏ.
    const mostOutliers = [...stats].sort(
        (a, b) => Number(b.outlier_count || 0) - Number(a.outlier_count || 0)
    )[0];
    paragraphs.push(
        `${mostOutliers.station_name} có số điểm ngoại lệ IQR nhiều nhất ` +
        `(${fmtInt(mostOutliers.outlier_count)} điểm, ${fmt(mostOutliers.outlier_percent || 0)}% số giờ hợp lệ). ` +
        `Ngoại lệ được giữ lại để khảo sát và không tự động xem là dữ liệu sai.`
    );

    // 6. Độ phủ và giới hạn do thiếu dữ liệu.
    if (coverage.length) {
        const lowestCoverage = [...coverage].sort(
            (a, b) => Number(a.observation_rate || 0) - Number(b.observation_rate || 0)
        )[0];
        paragraphs.push(
            `${lowestCoverage.station_name} có tỷ lệ khung giờ quan sát thấp nhất ` +
            `(${fmt(lowestCoverage.observation_rate || 0)}%). Khác biệt về độ phủ cần được cân nhắc ` +
            `vì số lượng quan sát không đồng đều có thể ảnh hưởng tính đại diện khi so sánh các trạm.`
        );
    }

    paragraphs.push(
        `Tập dữ liệu có ${fmtInt(summary.total_hours)} khung giờ, gồm ` +
        `${fmtInt(summary.valid_hours)} khung giờ có PM2.5 và ${fmtInt(summary.missing_hours)} khung giờ thiếu. ` +
        `Các khung giờ thiếu không được tự nội suy vào thống kê. Kết quả chỉ phản ánh ba vị trí quan trắc ` +
        `trong khoảng ${formatEDADate(summary.start_time)} – ${formatEDADate(summary.end_time)}, ` +
        `không đại diện tuyệt đối cho toàn bộ khu vực Hà Nội.`
    );

    host.innerHTML = `<ol>${paragraphs.map(p => `<li>${escapeHTML(p)}</li>`).join("")}</ol>`;
}

function renderEDAInsights(result) {
    const list = document.getElementById("edaInsightList");
    if (!list) return;

    const stats = [...(result.station_statistics || [])]
        .filter(item => Number.isFinite(Number(item.mean)))
        .sort((a, b) => Number(b.mean) - Number(a.mean));
    const coverage = [...(result.coverage || [])];
    const hourly = result.hourly_pattern || [];
    const insights = [];
    const fmt = value => Number(value).toLocaleString("vi-VN", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });

    if (stats.length >= 2) {
        const highest = stats[0];
        const lowest = stats[stats.length - 1];
        const difference = Number(highest.mean) - Number(lowest.mean);
        const percent = Number(lowest.mean) > 0
            ? (difference / Number(lowest.mean)) * 100
            : null;

        insights.push(
            `Xét theo PM2.5 trung bình trong giai đoạn nghiên cứu, ${highest.station_name} cao nhất (${fmt(highest.mean)} µg/m³), ` +
            `trong khi ${lowest.station_name} thấp nhất (${fmt(lowest.mean)} µg/m³).`
        );
        insights.push(
            `Chênh lệch trung bình giữa hai trạm là ${fmt(difference)} µg/m³` +
            (percent !== null ? ` (cao hơn khoảng ${fmt(percent)}% so với trạm thấp nhất).` : ".")
        );

        const mostVariable = [...stats].sort((a, b) => Number(b.std || 0) - Number(a.std || 0))[0];
        insights.push(
            `${mostVariable.station_name} có độ lệch chuẩn lớn nhất (${fmt(mostVariable.std || 0)} µg/m³), ` +
            `cho thấy PM2.5 biến động mạnh hơn giữa các khung giờ trong giai đoạn này.`
        );
    } else if (stats.length === 1) {
        const only = stats[0];
        insights.push(
            `Ở trạm ${only.station_name}, PM2.5 trung bình là ${fmt(only.mean)} µg/m³; ` +
            `giá trị nhỏ nhất ${fmt(only.min)} và lớn nhất ${fmt(only.max)} µg/m³ trong giai đoạn được chọn.`
        );
        insights.push("Đang chỉ lọc một trạm nên không thể kết luận trạm này cao hay thấp hơn các trạm còn lại.");
    } else {
        insights.push("Không đủ dữ liệu hợp lệ để đưa ra nhận xét so sánh giữa các trạm.");
    }

    if (hourly.length) {
        const peak = [...hourly].sort((a, b) => Number(b.mean) - Number(a.mean))[0];
        insights.push(
            `Theo biểu đồ biến động theo giờ, mức trung bình cao nhất xuất hiện vào khoảng ${String(peak.hour).padStart(2, "0")}:00 ` +
            `tại ${peak.station_name} (${fmt(peak.mean)} µg/m³). Đây là trung bình gộp theo giờ trong ngày, không phải một lần đo đơn lẻ.`
        );
    }

    if (coverage.length) {
        const lowestCoverage = [...coverage].sort(
            (a, b) => Number(a.observation_rate) - Number(b.observation_rate)
        )[0];
        insights.push(
            `${lowestCoverage.station_name} có tỷ lệ khung giờ có dữ liệu thấp nhất (${fmt(lowestCoverage.observation_rate)}%). ` +
            `Cần lưu ý độ phủ khi so sánh các trạm vì dữ liệu thiếu có thể ảnh hưởng tính đại diện.`
        );
    }

    const quality = result.quality || {};
    if (Number(quality.missing_pm25) > 0) {
        insights.push(
            `Bộ lọc hiện tại có ${Number(quality.missing_pm25).toLocaleString("vi-VN")} khung giờ thiếu PM2.5; ` +
            `các khung giờ này không được tự nội suy vào thống kê.`
        );
    }

    list.innerHTML = insights.map(item => `<li>${escapeHTML(item)}</li>`).join("");
}

function edaChartOptions(axisTitle) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { position: "bottom" } },
        scales: {
            x: { ticks: { maxRotation: 45, minRotation: 0 } },
            y: { beginAtZero: true, title: { display: true, text: axisTitle } }
        }
    };
}

function renderEDAStatistics(stats) {
    const body = document.getElementById("edaStatisticsBody");
    if (!body) return;
    if (!stats.length) {
        body.innerHTML = '<tr><td colspan="8">Không có dữ liệu phù hợp.</td></tr>';
        return;
    }
    body.innerHTML = stats.map(item => `
        <tr>
            <td>${escapeHTML(item.station_name)}</td>
            <td>${item.count}</td>
            <td>${item.mean}</td>
            <td>${item.median}</td>
            <td>${item.std}</td>
            <td>${item.min}</td>
            <td>${item.max}</td>
            <td>${item.outlier_count} (${item.outlier_percent}%)</td>
        </tr>
    `).join("");
}

function renderEDAQuality(quality) {
    const container = document.getElementById("edaQualityChecks");
    if (!container) return;
    const items = [
        ["Tổng số khung giờ", quality.total_rows],
        ["Có giá trị PM2.5", quality.valid_pm25],
        ["Thiếu giá trị PM2.5", quality.missing_pm25],
        ["Giá trị bằng 0", quality.zero_pm25],
        ["Giá trị âm", quality.negative_pm25],
        ["Trùng trạm - thời gian", quality.duplicate_station_hour]
    ];
    container.innerHTML = items.map(([label, value]) => `
        <div class="col-6 col-md-4">
            <div class="eda-quality-item">
                <small>${label}</small>
                <strong>${Number(value ?? 0).toLocaleString("vi-VN")}</strong>
            </div>
        </div>
    `).join("");
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[char]));
}


// ==================================================
// 6. TẢI DỮ LIỆU LỊCH SỬ
// ==================================================


// ==================================================
// K-MEANS CLUSTERING DASHBOARD
// ==================================================

async function loadKMeansAnalysis() {
    const errorBox = document.getElementById("kmeansError");
    if (!errorBox) return;
    try {
        errorBox.classList.add("d-none");
        const response = await fetch(`${API_URL}/clustering`);
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Không thể tải kết quả K-Means.");
        }
        kmeansPayload = data;
        renderKMeansDashboard(data);
    } catch (error) {
        errorBox.textContent = `${error.message} Hãy chạy python -m backend.cluster_pm25 để tạo các tệp kết quả.`;
        errorBox.classList.remove("d-none");
        console.error("Lỗi tải K-Means:", error);
    }
}

function destroyKMeansChart(key) {
    if (kmeansCharts[key]) {
        kmeansCharts[key].destroy();
        delete kmeansCharts[key];
    }
}

function createKMeansChart(key, canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;
    destroyKMeansChart(key);
    kmeansCharts[key] = new Chart(canvas, config);
}

function renderKMeansDashboard(data) {
    const colors = ["#2563eb", "#f59e0b", "#16a34a"];
    const labels = ["PM2.5 thấp", "PM2.5 trung bình", "PM2.5 cao"];
    const fmt = value => Number(value || 0).toLocaleString("vi-VN");
    document.getElementById("kmTotalHours").textContent = fmt(data.total_hours);
    document.getElementById("kmValidHours").textContent = fmt(data.valid_hours);
    document.getElementById("kmMissingHours").textContent = fmt(data.missing_hours);

    const summaryBody = document.getElementById("kmSummaryBody");
    summaryBody.innerHTML = (data.summary || []).map(row => `
        <tr><td>${escapeHTML(row.cluster_name)}</td><td>${fmt(row.so_khung_gio)}</td>
        <td>${Number(row.pm25_trung_binh).toFixed(2)}</td><td>${Number(row.pm25_min).toFixed(2)}</td>
        <td>${Number(row.pm25_max).toFixed(2)}</td><td>${Number(row.do_lech_chuan || 0).toFixed(2)}</td></tr>
    `).join("");

    const evaluation = data.evaluation || [];
    createKMeansChart("elbow", "kmElbowChart", {
        type: "line", data: { labels: evaluation.map(x => `K=${x.k}`), datasets: [{ label: "Inertia", data: evaluation.map(x => x.inertia), borderColor: "#2563eb", backgroundColor: "#2563eb", tension: 0.2 }] },
        options: { ...edaChartOptions("Inertia"), plugins: { legend: { display: false } } }
    });
    createKMeansChart("silhouette", "kmSilhouetteChart", {
        type: "line", data: { labels: evaluation.map(x => `K=${x.k}`), datasets: [{ label: "Silhouette Score", data: evaluation.map(x => x.silhouette_score), borderColor: "#16a34a", backgroundColor: "#16a34a", tension: 0.2 }] },
        options: { ...edaChartOptions("Silhouette Score"), scales: { ...edaChartOptions("Silhouette Score").scales, y: { beginAtZero: false, min: 0, max: 1, title: { display: true, text: "Silhouette Score" } } } }
    });

    createKMeansChart("cluster", "kmClusterChart", {
        type: "bar", data: { labels: (data.summary || []).map(x => x.cluster_name), datasets: [{ label: "Số khung giờ", data: (data.summary || []).map(x => x.so_khung_gio), backgroundColor: colors }] },
        options: edaChartOptions("Số khung giờ")
    });

    const hourly = data.hourly_distribution || [];
    createKMeansChart("hourly", "kmHourlyChart", {
        type: "bar", data: { labels: hourly.map(x => `${String(x.hour).padStart(2, "0")}:00`), datasets: [
            { label: labels[0], data: hourly.map(x => x.low), backgroundColor: colors[0], stack: "total" },
            { label: labels[1], data: hourly.map(x => x.medium), backgroundColor: colors[1], stack: "total" },
            { label: labels[2], data: hourly.map(x => x.high), backgroundColor: colors[2], stack: "total" }
        ] }, options: { ...edaChartOptions("Tỷ lệ (%)"), scales: { x: { stacked: true }, y: { stacked: true, min: 0, max: 100, title: { display: true, text: "Tỷ lệ (%)" } } } }
    });

    const stationSelect = document.getElementById("kmStationSelect");
    const stationNames = [...new Set((data.station_hourly || []).map(x => x.station_name))];
    stationSelect.innerHTML = stationNames.map(name => `<option value="${escapeHTML(name)}">${escapeHTML(name)}</option>`).join("");
    stationSelect.onchange = () => renderKMeansStationHourly(data, stationSelect.value, colors, labels);
    if (stationNames.length) renderKMeansStationHourly(data, stationNames[0], colors, labels);

    const comparison = data.station_comparison || [];
    createKMeansChart("stationHigh", "kmStationHighChart", {
        type: "bar", data: { labels: comparison.map(x => x.tram_quan_trac), datasets: [{ label: "Tỷ lệ cụm PM2.5 cao (%)", data: comparison.map(x => x.ty_le_pm25_cao), backgroundColor: "#16a34a" }] },
        options: { ...edaChartOptions("Tỷ lệ (%)"), plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, title: { display: true, text: "Tỷ lệ (%)" } } } }
    });
}

function renderKMeansStationHourly(data, stationName, colors, labels) {
    const rows = (data.station_hourly || []).filter(x => x.station_name === stationName);
    const byHour = Array.from({ length: 24 }, (_, hour) => ({ hour, values: [0, 0, 0] }));
    rows.forEach(row => { byHour[row.hour].values[row.cluster_id] = row.percent; });
    createKMeansChart("stationHourly", "kmStationHourlyChart", {
        type: "bar", data: { labels: byHour.map(x => `${String(x.hour).padStart(2, "0")}:00`), datasets: labels.map((label, clusterId) => ({ label, data: byHour.map(x => x.values[clusterId]), backgroundColor: colors[clusterId], stack: "total" })) },
        options: { ...edaChartOptions("Tỷ lệ (%)"), plugins: { legend: { position: "bottom" }, title: { display: true, text: stationName } }, scales: { x: { stacked: true }, y: { stacked: true, min: 0, max: 100, title: { display: true, text: "Tỷ lệ (%)" } } } }
    });
}

async function loadHistory() {

    const stationSelect = document.getElementById("stationSelect");

    if (!stationSelect || !pm25Chart) return;

    const stationId = stationSelect.value;

    if (!stationId) return;

    try {

        const response = await fetch(
            `${API_URL}/history?station_id=${encodeURIComponent(stationId)}`
        );

        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(
                result.message || "Không thể tải dữ liệu lịch sử."
            );
        }

        const records = result.data;

        pm25Chart.data.labels = records.map(
            item => item.time
        );

        pm25Chart.data.datasets[0].data = records.map(
            item => item.pm25
        );

        pm25Chart.data.datasets[0].label =
            `PM2.5 - ${result.station_name}`;

        pm25Chart.update();

        console.log(
            `Đã tải ${result.total_records} bản ghi lịch sử cho ${result.station_name}.`
        );

    } catch (error) {

        console.error("Lỗi tải dữ liệu lịch sử:", error);

        showNotification(error.message);

    }

}


// ==================================================
// 7. THIẾT LẬP CHỨC NĂNG DỰ ĐOÁN
// ==================================================

function setupPrediction() {

    const predictButton = document.getElementById("predictButton");

    const input = document.getElementById("pm25Input");

    if (!predictButton || !input) return;

    predictButton.addEventListener("click", predictPM25);

    // Tạo nút tự động lấy 25 giờ dữ liệu
    const autoButton = document.createElement("button");

    autoButton.type = "button";

    autoButton.id = "loadLatestButton";

    autoButton.className = "btn btn-outline-primary btn-sm mt-2";

    autoButton.innerHTML =
        '<i class="bi bi-cloud-download"></i> Tự động lấy 25 giờ gần nhất';

    input.insertAdjacentElement("afterend", autoButton);

    autoButton.addEventListener("click", loadLatestValues);

    // Nếu sửa dữ liệu thủ công thì bỏ timestamp cũ
    input.addEventListener("input", () => {

        selectedInputTimestamp = null;

    });

}


// ==================================================
// 8. TỰ ĐỘNG LẤY 25 GIỜ PM2.5 GẦN NHẤT
// ==================================================

async function loadLatestValues(options = {}) {

    const stationSelect = document.getElementById("stationSelect");

    const input = document.getElementById("pm25Input");

    const button = document.getElementById("loadLatestButton");

    if (!stationSelect || !input || !button) return;

    const stationId = stationSelect.value;

    if (!stationId) {

        showNotification("Vui lòng chọn trạm quan trắc.");

        return;

    }

    button.disabled = true;

    button.innerHTML =
        '<span class="spinner-border spinner-border-sm"></span> Đang tải dữ liệu...';

    try {

        const response = await fetch(
            `${API_URL}/latest-input?station_id=${encodeURIComponent(stationId)}`
        );

        const result = await response.json();

        if (!response.ok || !result.success) {

            throw new Error(
                result.message || "Không thể lấy dữ liệu."
            );

        }

        if (
            !Array.isArray(result.values) ||
            result.values.length !== 25
        ) {

            throw new Error(
                "API không trả về đủ 25 giá trị."
            );

        }

        // Điền dữ liệu vào ô nhập
        input.value = result.values.join(", ");

        // Lưu thời gian của giá trị cuối cùng
        selectedInputTimestamp = result.timestamp;

        const latestTime = new Date(result.latest_time_local);

        const formattedTime = formatDateTime(
            latestTime.toISOString()
        );

        if (!options.silent) {
            showNotification(
                `Đã lấy thành công 25 giờ dữ liệu liên tiếp.\n\n` +
                `Trạm: ${result.station_name}\n` +
                `Khoảng đo gần nhất: ${
                    formatDateTime(
                        latestTime.toISOString()
                    )
                } – ${
                    formatDateTime(
                        new Date(
                            latestTime.getTime() + 60 * 60 * 1000
                        ).toISOString()
                    )
                }\n` +
                `Nguồn: ${result.data_source}`
            );
        }

        console.log("25 giá trị đã tải:", result.values);

    } catch (error) {

        console.error("Lỗi lấy dữ liệu:", error);

        if (!options.silent) {
            showNotification(error.message);
        }

    } finally {

        button.disabled = false;

        button.innerHTML =
            '<i class="bi bi-cloud-download"></i> Tự động lấy 25 giờ gần nhất';

    }

}


// ==================================================
// 9. DỰ ĐOÁN PM2.5
// ==================================================

async function predictPM25() {

    const stationSelect = document.getElementById("stationSelect");

    const inputElement = document.getElementById("pm25Input");

    const resultBox = document.getElementById("predictionResult");

    const resultValue = document.getElementById("predictedValue");

    const resultInfo = document.getElementById("predictionInfo");

    const button = document.getElementById("predictButton");

    if (
        !stationSelect ||
        !inputElement ||
        !resultBox ||
        !resultValue ||
        !resultInfo ||
        !button
    ) {

        showNotification(
            "Không tìm thấy đầy đủ thành phần của biểu mẫu dự đoán."
        );

        return;

    }

    const stationId = stationSelect.value;

    // Kiểm tra điều kiện dữ liệu trước khi dự đoán
    try {
        const statusResponse = await fetch(`${API_URL}/station-status`);
        const statusResult = await statusResponse.json();

        if (!statusResponse.ok || !statusResult.success) {
            throw new Error("Không thể kiểm tra trạng thái dữ liệu trạm.");
        }

        const stationStatus = statusResult.stations.find(
            item => String(item.station_id) === String(stationId)
        );

        if (!stationStatus || !stationStatus.can_predict) {
            showNotification(
                stationStatus?.message || "Trạm chưa đủ điều kiện dự đoán."
            );
            return;
        }
    } catch (error) {
        showNotification(error.message);
        return;
    }

    const input = inputElement.value.trim();

    if (!input) {

        showNotification(
            "Vui lòng lấy dữ liệu tự động hoặc nhập 25 giá trị PM2.5."
        );

        return;

    }

    // Tách dữ liệu bằng dấu phẩy, chấm phẩy hoặc khoảng trắng
    const values = input
        .split(/[,;\s]+/)
        .filter(value => value !== "")
        .map(Number);

    if (values.length !== 25) {

        showNotification(
            `Cần đúng 25 giá trị PM2.5. Hiện tại có ${values.length} giá trị.`
        );

        return;

    }

    if (
        values.some(
            value => !Number.isFinite(value) || value < 0
        )
    ) {

        showNotification(
            "Các giá trị PM2.5 phải là số không âm hợp lệ."
        );

        return;

    }

    button.disabled = true;

    const originalButtonHTML = button.innerHTML;

    button.innerHTML =
        '<span class="spinner-border spinner-border-sm"></span> Đang dự đoán...';

    try {

        const requestBody = {

            station_id: stationId,

            values: values

        };

        // Nếu dữ liệu lấy tự động, gửi kèm thời điểm thực tế
        if (selectedInputTimestamp) {

            requestBody.timestamp = selectedInputTimestamp;

        }

        const response = await fetch(
            `${API_URL}/predict`,
            {

                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify(requestBody)

            }
        );

        const result = await response.json();

        if (!response.ok || !result.success) {

            throw new Error(
                result.message || "Dự đoán thất bại."
            );

        }

        // Xác định khoảng thời gian dự báo
        const targetStart = new Date(result.target_time);
        const targetEnd = new Date(targetStart.getTime() + 60 * 60 * 1000);

        const formatHour = date => date.toLocaleTimeString("vi-VN", {
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
            timeZone: "Asia/Ho_Chi_Minh"
        });

        const formatDate = date => date.toLocaleDateString("vi-VN", {
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
            timeZone: "Asia/Ho_Chi_Minh"
        });

        const predictionPeriodLabel = document.querySelector(
            "#predictionResult > p"
        );

        if (predictionPeriodLabel) {
            predictionPeriodLabel.textContent =
                `Dự báo PM2.5 trung bình trong khoảng ${formatHour(targetStart)}–${formatHour(targetEnd)} ngày ${formatDate(targetStart)}`;
        }

        // Hiển thị giá trị dự đoán
        resultValue.textContent = Number(
            result.predicted_pm25_next_hour
        ).toFixed(2);

        const quality = result.air_quality;

        const qualityColors = {

            success: "#16a34a",

            warning: "#ca8a04",

            orange: "#ea580c",

            danger: "#dc2626",

            purple: "#9333ea",

            dark: "#7f1d1d"

        };

        const qualityColor =
            qualityColors[quality.color] || "#64748b";

        // Hiển thị phần đánh giá chất lượng không khí
        const diagnosisHTML = `

            <div style="
                margin-top: 20px;
                padding: 18px;
                background: #ffffff;
                border-radius: 12px;
                border: 1px solid #e2e8f0;
                text-align: left;
            ">

                <h5 style="margin-bottom: 14px;">
                    Đánh giá chất lượng không khí
                </h5>

                <span style="
                    display: inline-block;
                    padding: 8px 18px;
                    border-radius: 20px;
                    color: white;
                    background: ${qualityColor};
                    font-weight: 700;
                ">
                    ${escapeHTML(quality.level)}
                </span>

                <p style="margin-top: 14px; margin-bottom: 8px;">
                    <strong>PM2.5 dự đoán:</strong>
                    ${Number(quality.pm25).toFixed(2)} µg/m³
                </p>

                <p style="margin-bottom: 8px;">
                    <strong>Khuyến nghị:</strong>
                    ${escapeHTML(quality.advice)}
                </p>

                <small style="color: #64748b;">
                    Phân loại tham khảo theo nồng độ PM2.5 dự báo tại mốc thời gian trên, không phải VN_AQI chính thức.
                </small>

            </div>

        `;

        resultInfo.innerHTML = `

            <p>
                <strong>Trạm:</strong>
                ${escapeHTML(result.station_name)}
            </p>

            <p>
                <strong>PM2.5 trung bình thực tế (${formatHour(new Date(result.measurement_time))}–${formatHour(new Date(result.measurement_end_time))}):</strong>
                ${Number(result.current_pm25).toFixed(2)}
                µg/m³
            </p>

            <p>
                <strong>Thời điểm kết thúc khoảng đo:</strong>
                ${escapeHTML(formatDateTime(result.measurement_end_time))}
            </p>

            <p>
                <strong>Thời điểm thực hiện dự đoán:</strong>
                ${escapeHTML(formatDateTime(result.prediction_time))}
            </p>

            <p>
                <strong>Khoảng thời gian dự báo:</strong>
                ${formatHour(targetStart)}–${formatHour(targetEnd)}
                ngày ${formatDate(targetStart)}
            </p>

            <p>
                <strong>Mô hình:</strong>
                ${escapeHTML(result.model)}
            </p>

            ${diagnosisHTML}

        `;

        resultBox.classList.remove("d-none");

        resultBox.scrollIntoView({
            behavior: "smooth",
            block: "nearest"
        });

        console.log("Kết quả dự đoán:", result);

    } catch (error) {

        console.error("Lỗi dự đoán:", error);

        showNotification(error.message);

    } finally {

        button.disabled = false;

        button.innerHTML = originalButtonHTML;

    }

}



// ==================================================
// 10. ĐỒNG BỘ DỮ LIỆU TỪ VPS VỀ LOCAL
// ==================================================

let isSyncingLiveData = false;

async function refreshCurrentStationStatus() {
    try {
        const response = await fetch(
            `${API_URL}/stations`,
            { cache: "no-store" }
        );

        const result = await response.json();

        if (!response.ok || !result.success) return;

        const stationSelect = document.getElementById("stationSelect");
        if (!stationSelect) return;

        const station = result.stations.find(
            item => String(item.station_id) === String(stationSelect.value)
        );

        if (!station) return;

        const statusLabel = document.getElementById("stationStatusLabel");
        const statusInfo = document.getElementById("stationStatusInfo");
        const statusBox = document.getElementById("stationStatus");

        if (!statusLabel || !statusInfo || !statusBox) return;

        statusLabel.textContent = station.status_label;

        const classes = {
            fresh: "status-fresh",
            waiting: "status-waiting",
            stale: "status-stale",
            no_data: "status-no-data",
            unknown: "status-unknown"
        };

        statusBox.className = "station-status-panel mt-3";
        statusBox.classList.add(
            classes[station.status] || "status-unknown"
        );

        if (station.latest_time && station.age_hours !== null) {
            statusInfo.textContent =
                `${station.status_message} ` +
                `Thời điểm kết thúc khoảng đo: ${
                    formatDateTime(
                        new Date(
                            new Date(station.latest_time).getTime()
                            + 60 * 60 * 1000
                        ).toISOString()
                    )
                }. ` +
                `Đã qua ${Number(station.age_hours).toFixed(2)} giờ.`;
        } else {
            statusInfo.textContent = station.status_message;
        }

    } catch (error) {
        console.warn("Không thể làm mới trạng thái trạm:", error);
    }
}

async function syncLiveDataFromVPS() {

    // Không cho phép nhiều lần đồng bộ chạy đồng thời
    if (isSyncingLiveData) {
        console.log("Đang đồng bộ dữ liệu, bỏ qua lượt kiểm tra này.");
        return;
    }

    isSyncingLiveData = true;

    try {
        const response = await fetch(`${API_URL}/sync-live`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            cache: "no-store"
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            console.warn(
                "Đồng bộ VPS chưa thành công:",
                result.message,
                result.errors
            );
            return;
        }

        const stationSelect = document.getElementById("stationSelect");

        const selectedStation = String(
            stationSelect?.value || ""
        );

        const changed = (result.changed_station_ids || []).map(String);

        // Luôn cập nhật trạng thái vì thời gian dữ liệu có thể thay đổi
        await refreshCurrentStationStatus();

        if (changed.length > 0) {

            console.log(
                "Đã nhận dữ liệu mới từ VPS:",
                result.stations
            );

            // Chỉ tải lại lịch sử nếu trạm đang chọn có dữ liệu mới
            if (changed.includes(selectedStation)) {

                await loadHistory();

                const input = document.getElementById("pm25Input");

                // Chỉ tự điền lại nếu ô trống hoặc dữ liệu được lấy tự động
                if (
                    input &&
                    (!input.value.trim() || selectedInputTimestamp !== null)
                ) {
                    await loadLatestValues({ silent: true });
                }
            }

        } else {
            console.log("Đồng bộ VPS: chưa có bản ghi mới hơn.");
        }

    } catch (error) {

        console.warn(
            "Không thể kết nối VPS để đồng bộ dữ liệu:",
            error
        );

    } finally {

        isSyncingLiveData = false;
    }
}



// ==================================================
// 11. ĐỊNH DẠNG THỜI GIAN
// ==================================================

function formatDateTime(value) {

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleString(
        "vi-VN",
        {
            timeZone: "Asia/Ho_Chi_Minh"
        }
    );

}


// ==================================================
// 12. ĐIỀU HƯỚNG MENU
// ==================================================

function setupNavigation() {

    const menuItems = document.querySelectorAll(".menu-item");

    menuItems.forEach(item => {

        item.addEventListener("click", () => {

            menuItems.forEach(menu => {
                menu.classList.remove("active");
            });

            item.classList.add("active");

        });

    });

}


// ==================================================
// 13. THÔNG BÁO
// ==================================================

function showNotification(message) {

    alert(message);

}


// ==================================================
// 14. LÀM SẠCH NỘI DUNG HTML
// ==================================================

function escapeHTML(value) {

    return String(value).replace(
        /[&<>"']/g,
        character => {

            const entities = {

                "&": "&amp;",

                "<": "&lt;",

                ">": "&gt;",

                '"': "&quot;",

                "'": "&#39;"

            };

            return entities[character];

        }
    );

}


// ==================================================
// ADVANCED MODEL EVALUATION
// ==================================================

let recurrentMetricsChart = null;

async function loadModelEvaluation() {
    const errorBox = document.getElementById("modelEvaluationError");
    if (!document.getElementById("advancedModelEvaluation")) return;

    try {
        const response = await fetch(`${API_URL}/model-evaluation`);
        const result = await response.json();

        if (!response.ok || !result.success) {
            throw new Error(result.message || "Không tải được kết quả đánh giá.");
        }

        renderRecurrentComparison(result.common_comparison);
        renderThresholdComparison(result.threshold_comparison);

        const charts = result.charts || {};
        const cacheKey = `?v=${Date.now()}`;
        const API_ORIGIN = new URL(API_URL, window.location.href).origin;

        const multi = document.getElementById("multiclassConfusionImage");
        const binaryDefault = document.getElementById("binaryDefaultImage");
        const binaryOptimal = document.getElementById("binaryOptimalImage");

        if (multi && charts.multiclass) {
            multi.src = `${API_ORIGIN}${charts.multiclass}${cacheKey}`;
        }
        if (binaryDefault && charts.binary_default) {
            binaryDefault.src = `${API_ORIGIN}${charts.binary_default}${cacheKey}`;
        }
        if (binaryOptimal && charts.binary_optimal) {
            binaryOptimal.src = `${API_ORIGIN}${charts.binary_optimal}${cacheKey}`;
        }

        const config = result.threshold_config || {};
        const label = document.getElementById("optimalThresholdLabel");

        if (label) {
            label.textContent =
                `Ngưỡng tối ưu: ${Number(config.optimal_threshold).toFixed(2)} µg/m³`;
        }

        if (errorBox) errorBox.classList.add("d-none");

    } catch (error) {
        console.error("Model evaluation error:", error);
        if (errorBox) {
            errorBox.textContent =
                "Không thể tải dữ liệu đánh giá mô hình: " + error.message;
            errorBox.classList.remove("d-none");
        }
    }
}

function renderRecurrentComparison(data) {
    const body = document.getElementById("recurrentComparisonBody");
    const samples = document.getElementById("commonTestSamples");
    if (!body || !data) return;

    if (samples) samples.textContent = `${data.samples} mẫu Test chung`;

    const models = data.models || [];
    const best = [...models].sort(
        (a, b) => Number(a.RMSE) - Number(b.RMSE)
    )[0];

    body.innerHTML = models.map(item => {
        const isBest = item.Model === best?.Model;
        return `
            <tr class="${isBest ? "evaluation-best-row" : ""}">
                <td>
                    ${escapeHTML(item.Model)}
                    ${isBest ? '<span class="best-label">RMSE tốt nhất</span>' : ""}
                </td>
                <td>${Number(item.MAE).toFixed(4)}</td>
                <td>${Number(item.RMSE).toFixed(4)}</td>
                <td>${Number(item.R2).toFixed(4)}</td>
            </tr>
        `;
    }).join("");

    renderRecurrentMetricsChart(models);
}

function renderRecurrentMetricsChart(models) {
    const canvas = document.getElementById("recurrentMetricsChart");
    if (!canvas || typeof Chart === "undefined") return;

    if (recurrentMetricsChart) recurrentMetricsChart.destroy();

    recurrentMetricsChart = new Chart(canvas, {
        type: "bar",
        data: {
            labels: models.map(item => item.Model),
            datasets: [
                {
                    label: "MAE",
                    data: models.map(item => Number(item.MAE)),
                    backgroundColor: "#3b82f6",
                    borderRadius: 5
                },
                {
                    label: "RMSE",
                    data: models.map(item => Number(item.RMSE)),
                    backgroundColor: "#f59e0b",
                    borderRadius: 5
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: { position: "bottom" }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    title: {
                        display: true,
                        text: "PM2.5 (µg/m³)"
                    }
                }
            }
        }
    });
}

function renderThresholdComparison(data) {
    const body = document.getElementById("thresholdComparisonBody");
    if (!body) return;

    const rows = (data || []).filter(item => item.Dataset === "Test");

    body.innerHTML = rows.map(item => `
        <tr>
            <td>
                ${escapeHTML(item.Threshold_Type)}
                <br><small>${Number(item.Threshold_ug_m3).toFixed(2)} µg/m³</small>
            </td>
            <td>${(Number(item.Accuracy) * 100).toFixed(2)}%</td>
            <td>${(Number(item.Precision) * 100).toFixed(2)}%</td>
            <td>${(Number(item.Recall) * 100).toFixed(2)}%</td>
            <td>${(Number(item.F1) * 100).toFixed(2)}%</td>
        </tr>
    `).join("");
}
