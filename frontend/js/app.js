
// ==================================================
// 1. CẤU HÌNH
// ==================================================

const API_URL = "/api";

let pm25Chart = null;
let selectedInputTimestamp = null;


// ==================================================
// 2. KHỞI TẠO WEBSITE
// ==================================================

document.addEventListener("DOMContentLoaded", async () => {

    showCurrentDate();

    initializeChart();

    setupPrediction();

    setupNavigation();

    await loadStations();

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

        stationSelect.innerHTML = "";

        result.stations.forEach(station => {

            const option = document.createElement("option");

            option.value = station.station_id;
            option.textContent = station.station_name;

            stationSelect.appendChild(option);

        });

        stationSelect.addEventListener("change", () => {

            // Không giữ thời gian của trạm cũ
            selectedInputTimestamp = null;

            const input = document.getElementById("pm25Input");

            if (input) input.value = "";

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
// 6. TẢI DỮ LIỆU LỊCH SỬ
// ==================================================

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

async function loadLatestValues() {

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

        showNotification(
            `Đã lấy thành công 25 giờ dữ liệu liên tiếp.\n\n` +
            `Trạm: ${result.station_name}\n` +
            `Thời điểm mới nhất: ${formattedTime}\n` +
            `Nguồn: ${result.data_source}`
        );

        console.log("25 giá trị đã tải:", result.values);

    } catch (error) {

        console.error("Lỗi lấy dữ liệu:", error);

        showNotification(error.message);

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
                    Phân loại tham khảo theo nồng độ PM2.5 dự đoán
                    trong 1 giờ, không phải VN_AQI chính thức.
                </small>

            </div>

        `;

        resultInfo.innerHTML = `

            <p>
                <strong>Trạm:</strong>
                ${escapeHTML(result.station_name)}
            </p>

            <p>
                <strong>PM2.5 hiện tại:</strong>
                ${Number(result.current_pm25).toFixed(2)}
                µg/m³
            </p>

            <p>
                <strong>Thời điểm đo gần nhất:</strong>
                ${escapeHTML(formatDateTime(result.measurement_time))}
            </p>

            <p>
                <strong>Thời điểm thực hiện dự đoán:</strong>
                ${escapeHTML(formatDateTime(result.prediction_time))}
            </p>

            <p>
                <strong>Thời điểm dự báo:</strong>
                ${escapeHTML(formatDateTime(result.target_time))}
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
// 10. ĐỊNH DẠNG THỜI GIAN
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
// 11. ĐIỀU HƯỚNG MENU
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
// 12. THÔNG BÁO
// ==================================================

function showNotification(message) {

    alert(message);

}


// ==================================================
// 13. LÀM SẠCH NỘI DUNG HTML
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
