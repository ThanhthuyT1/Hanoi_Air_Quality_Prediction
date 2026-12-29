// ==================================================
// GIS MODULE - HANOI AIR QUALITY
// Uses station locations and metadata from OpenAQ GeoJSON.
// No live PM2.5 concentration is inferred from station metadata.
// ==================================================

let gisMapInstance = null;
let gisGeoJsonFeatures = [];
let gisPM25BySensor = {};
let gisMarkersLayer = null;
let gisBufferCircle = null;
let gisBufferLocationIds = new Set();
let gisSelectedBufferFeature = null;
let gisMapClickMarker = null;
let gisRouteLayer = null;
let gisStraightLineLayer = null;
let gisWardBoundaryLayer = null;
let gisWardBoundaryFeatures = [];
let gisWardDensityVisible = false;
let gisCoverageLayer = null;
let gisVoronoiLayer = null;

function initializeGISMap() {
    const mapElement = document.getElementById("gisMap");
    if (!mapElement || typeof L === "undefined") return;

    if (gisMapInstance) {
        setTimeout(() => gisMapInstance.invalidateSize(), 150);
        return;
    }

    gisMapInstance = L.map("gisMap", {
        scrollWheelZoom: true
    }).setView([21.0285, 105.8542], 10);

    // Esri World Street Map: OpenStreetMap tile requests were blocked on this VPS.
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
        maxZoom: 19,
        attribution: 'Tiles &copy; Esri'
    }).addTo(gisMapInstance);

    gisMarkersLayer = L.featureGroup().addTo(gisMapInstance);

    gisMapInstance.on("click", handleGISMapClick);
    setupGISControls();
    loadGISStations();
}

async function loadGISPM25Data() {
    gisPM25BySensor = {};

    const coreFeatures = gisGeoJsonFeatures.filter(
        feature => feature.properties?.project_core_station
    );

    const tasks = coreFeatures.map(async feature => {
        const sensors = feature.properties.sensors || [];
        const pm25Sensor = sensors.find(
            sensor => String(sensor.parameter).toLowerCase() === "pm25"
        );

        if (!pm25Sensor?.sensor_id) return;

        try {
            const response = await fetch(
                `${API_URL}/history?station_id=${encodeURIComponent(pm25Sensor.sensor_id)}`
            );
            const payload = await response.json();

            if (!response.ok || !payload.success || !payload.data?.length) return;

            const latest = payload.data[payload.data.length - 1];

            gisPM25BySensor[String(pm25Sensor.sensor_id)] = {
                pm25: Number(latest.pm25),
                time: latest.time,
                latestTime: payload.latest_time || null,
                stationName: payload.station_name || feature.properties.name
            };
        } catch (error) {
            console.warn(
                `Không tải được PM2.5 sensor ${pm25Sensor.sensor_id}:`,
                error
            );
        }
    });

    await Promise.all(tasks);
}

async function loadGISStations() {
    const status = document.getElementById("gisBufferInfo");
    try {
        const response = await fetch(`${API_URL}/gis/stations`);
        const payload = await response.json();

        if (!response.ok || !payload.success || !payload.geojson) {
            throw new Error(payload.message || "Không tải được dữ liệu GIS.");
        }

        gisGeoJsonFeatures = (payload.geojson.features || []).filter(feature =>
            feature.geometry &&
            feature.geometry.type === "Point" &&
            Array.isArray(feature.geometry.coordinates) &&
            feature.geometry.coordinates.length >= 2
        );

        populateGISBufferSelect();
        updateGISStatistics();

        await loadGISPM25Data();

        renderGISMarkers();
        loadGISWardBoundaries();

        const bounds = gisMarkersLayer.getBounds();
        if (bounds.isValid()) gisMapInstance.fitBounds(bounds.pad(0.12));

        if (status) {
            status.textContent = `Đã tải ${gisGeoJsonFeatures.length} địa điểm từ dữ liệu GeoJSON.`;
        }
    } catch (error) {
        console.error("GIS loading error:", error);
        if (status) {
            status.textContent = `Không thể tải dữ liệu GIS: ${error.message}`;
        }
        showGISMapError(error.message);
    }
}

function setupGISControls() {
    const ids = [
        "gisSearchInput",
        "gisParameterFilter",
        "gisFreshnessFilter",
        "gisCoreOnly"
    ];

    ids.forEach(id => {
        const element = document.getElementById(id);
        if (!element) return;
        element.addEventListener("input", renderGISMarkers);
        element.addEventListener("change", renderGISMarkers);
    });

    document.getElementById("gisToggleWardDensity")?.addEventListener("click", showGISWardDensity);
    document.getElementById("gisHideWardDensity")?.addEventListener("click", hideGISWardDensity);
    document.getElementById("gisAnalyzeCoverage")?.addEventListener("click", analyzeGISCoverageGaps);
    document.getElementById("gisClearCoverage")?.addEventListener("click", clearGISCoverageGaps);
    document.getElementById("gisShowVoronoi")?.addEventListener("click", showGISVoronoi);
    document.getElementById("gisClearVoronoi")?.addEventListener("click", clearGISVoronoi);
    document.getElementById("gisDrawBuffer")?.addEventListener("click", drawGISBuffer);
    document.getElementById("gisClearBuffer")?.addEventListener("click", clearGISBuffer);
    document.getElementById("gisBufferStation")?.addEventListener("change", () => {
        const selectedId = Number(document.getElementById("gisBufferStation").value);
        gisSelectedBufferFeature = gisGeoJsonFeatures.find(
            feature => Number(feature.properties.location_id) === selectedId
        ) || null;
    });
}

function getGISFreshness(feature) {
    const value = feature.properties.datetime_last;
    if (!value) return "unknown";

    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return "unknown";

    const ageDays = (Date.now() - parsed.getTime()) / 86400000;
    return ageDays <= 30 ? "recent" : "stale";
}

function getGISPM25Reading(p) {
    const pm25Sensor = (p.sensors || []).find(
        sensor => String(sensor.parameter).toLowerCase() === "pm25"
    );

    if (!pm25Sensor?.sensor_id) return null;

    return gisPM25BySensor[String(pm25Sensor.sensor_id)] || null;
}

function getGISPM25Color(value) {
    if (!Number.isFinite(value) || value < 0) return "#64748b";
    if (value <= 15) return "#16a34a";
    if (value <= 25) return "#eab308";
    if (value <= 37.5) return "#f97316";
    if (value <= 75) return "#dc2626";
    return "#7e22ce";
}

function getGISMarkerColor(feature) {
    const p = feature.properties || {};

    if (p.project_core_station) {
        const reading = getGISPM25Reading(p);
        if (reading && Number.isFinite(reading.pm25)) {
            return getGISPM25Color(reading.pm25);
        }
    }

    const freshness = getGISFreshness(feature);
    if (freshness === "recent") return "#16a34a";
    if (freshness === "stale") return "#64748b";
    return "#d97706";
}

function renderGISMarkers() {
    if (!gisMarkersLayer || !gisMapInstance) return;

    gisMarkersLayer.clearLayers();

    const search = (document.getElementById("gisSearchInput")?.value || "")
        .trim().toLocaleLowerCase("vi");
    const parameter = document.getElementById("gisParameterFilter")?.value || "all";
    const freshness = document.getElementById("gisFreshnessFilter")?.value || "all";
    const coreOnly = document.getElementById("gisCoreOnly")?.checked || false;

    const visible = gisGeoJsonFeatures.filter(feature => {
        const p = feature.properties || {};
        const searchable = `${p.name || ""} ${p.owner || ""} ${p.provider || ""} ${p.locality || ""}`
            .toLocaleLowerCase("vi");
        const parameters = String(p.parameters || "").toLowerCase().split(",").map(x => x.trim());

        if (search && !searchable.includes(search)) return false;
        if (parameter !== "all" && !parameters.includes(parameter)) return false;
        if (freshness !== "all" && getGISFreshness(feature) !== freshness) return false;
        if (coreOnly && !p.project_core_station) return false;
        return true;
    });

    visible.forEach(feature => {
        const p = feature.properties;
        const [longitude, latitude] = feature.geometry.coordinates;
        const core = Boolean(p.project_core_station);

        const insideBuffer = gisBufferLocationIds.has(
            Number(p.location_id)
        );

        const marker = L.circleMarker([latitude, longitude], {
            radius: insideBuffer ? 10 : (core ? 9 : 6),
            color: insideBuffer ? "#7c3aed" : (core ? "#4c1d95" : "#ffffff"),
            weight: insideBuffer ? 3 : (core ? 3 : 1.5),
            fillColor: insideBuffer ? "#a855f7" : getGISMarkerColor(feature),
            fillOpacity: 0.95
        });

        marker.bindPopup(buildGISPopup(p), { maxWidth: 310 });
        marker.addTo(gisMarkersLayer);
    });

    const visibleCount = document.getElementById("gisVisibleLocations");
    if (visibleCount) visibleCount.textContent = visible.length;
    if (gisMarkersLayer && gisMapInstance) gisMarkersLayer.bringToFront();
}

function buildGISPopup(p) {
    const freshness = getGISFreshness({ properties: p });
    const freshnessLabel = freshness === "recent"
        ? "Có dữ liệu trong 30 ngày"
        : freshness === "stale"
            ? "Dữ liệu cũ hơn 30 ngày"
            : "Chưa có thời gian cập nhật";

    const parameters = String(p.parameters || "Chưa rõ")
        .split(",")
        .map(value => `<span class="gis-popup-tag">${escapeHTML(value.trim().toUpperCase())}</span>`)
        .join(" ");

    const reading = p.project_core_station ? getGISPM25Reading(p) : null;
    const pm25HTML = reading && Number.isFinite(reading.pm25)
        ? `<div><b>PM2.5:</b> <strong style="color:${getGISPM25Color(reading.pm25)}">${reading.pm25.toFixed(2)} µg/m³</strong></div>
           <div><b>Thời điểm đo:</b> ${escapeHTML(reading.time || "Chưa rõ")}</div>`
        : (p.project_core_station
            ? '<div><b>PM2.5:</b> Chưa có dữ liệu đo</div>'
            : "");

    return `
        <div class="gis-popup">
            <strong>${escapeHTML(p.name || "Không có tên")}</strong>
            ${p.project_core_station ? '<div class="gis-popup-core">Trạm nghiên cứu của dự án</div>' : ""}
            ${pm25HTML}
            <div><b>Location ID:</b> ${escapeHTML(p.location_id)}</div>
            <div><b>Đơn vị:</b> ${escapeHTML(p.provider || p.owner || "Chưa rõ")}</div>
            <div><b>Thông số:</b><br>${parameters}</div>
            <div><b>Cập nhật cuối metadata:</b> ${escapeHTML(p.datetime_last || "Chưa có thông tin")}</div>
            <div><b>Trạng thái metadata:</b> ${freshnessLabel}</div>
            <div><b>Tọa độ:</b> ${Number(p.latitude).toFixed(5)}, ${Number(p.longitude).toFixed(5)}</div>
        </div>
    `;
}

function populateGISBufferSelect() {
    const select = document.getElementById("gisBufferStation");
    if (!select) return;

    const sorted = [...gisGeoJsonFeatures].sort((a, b) =>
        String(a.properties.name || "").localeCompare(
            String(b.properties.name || ""), "vi"
        )
    );

    select.innerHTML = '<option value="">Chọn địa điểm...</option>' +
        sorted.map(feature => {
            const p = feature.properties;
            const coreLabel = p.project_core_station ? " ★" : "";
            return `<option value="${Number(p.location_id)}">${escapeHTML(p.name || `Location ${p.location_id}`)}${coreLabel}</option>`;
        }).join("");
}



function drawGISBuffer() {
    const select = document.getElementById("gisBufferStation");
    const radiusSelect = document.getElementById("gisBufferRadius");
    const info = document.getElementById("gisBufferInfo");

    if (!select || !radiusSelect || !info) return;

    const locationId = Number(select.value);
    const feature = gisGeoJsonFeatures.find(
        item => Number(item.properties.location_id) === locationId
    );

    if (!feature) {
        info.textContent = "Vui lòng chọn một địa điểm quan trắc.";
        return;
    }

    const radius = Number(radiusSelect.value);
    const radiusKm = radius / 1000;
    const [longitude, latitude] = feature.geometry.coordinates;

    clearGISBuffer();
    gisSelectedBufferFeature = feature;

    gisBufferCircle = L.circle([latitude, longitude], {
        radius: radius,
        color: "#2563eb",
        weight: 2,
        fillColor: "#60a5fa",
        fillOpacity: 0.16
    }).addTo(gisMapInstance);

    // Tính khoảng cách từ tâm Buffer đến tất cả địa điểm OpenAQ
    const results = gisGeoJsonFeatures.map(item => {
        const [lon, lat] = item.geometry.coordinates;
        const distance = gisHaversineKm(latitude, longitude, lat, lon);

        return {
            feature: item,
            distance,
            inside: distance <= radiusKm
        };
    });

    const inside = results
        .filter(item => item.inside)
        .sort((a, b) => a.distance - b.distance);

    const outsideCount = results.length - inside.length;

    // Lưu ID để tô màu các điểm nằm trong vùng đệm
    gisBufferLocationIds = new Set(
        inside.map(item => Number(item.feature.properties.location_id))
    );

    renderGISMarkers();

    gisMapInstance.fitBounds(
        gisBufferCircle.getBounds(),
        { padding: [25, 25] }
    );

    const rows = inside.map(item => {
        const p = item.feature.properties;

        return `
            <div style="padding:7px 0;border-bottom:1px solid #e2e8f0;">
                <strong>${escapeHTML(p.name || "Không có tên")}</strong>
                <div style="font-size:12px;color:#64748b;">
                    Location ID: ${escapeHTML(p.location_id)}<br>
                    Khoảng cách: <b>${item.distance.toFixed(2)} km</b>
                </div>
            </div>
        `;
    }).join("");

    info.innerHTML = `
        <strong>${escapeHTML(feature.properties.name || "Địa điểm đã chọn")}</strong>
        <div class="mt-2">
            Bán kính Buffer: <b>${radius.toLocaleString("vi-VN")} m</b><br>
            Tổng địa điểm: <b>${results.length}</b><br>
            <span style="color:#16a34a">
                Nằm trong vùng đệm: <b>${inside.length}</b>
            </span><br>
            <span style="color:#64748b">
                Nằm ngoài vùng đệm: <b>${outsideCount}</b>
            </span>
        </div>
        <hr>
        <strong>Danh sách địa điểm trong vùng đệm</strong>
        <div style="max-height:220px;overflow-y:auto;margin-top:8px;">
            ${rows || "<p>Không có địa điểm quan trắc nào trong vùng đệm.</p>"}
        </div>
        <small class="gis-analysis-note">
            Khoảng cách được tính bằng công thức Haversine,
            là khoảng cách đường chim bay, không phải khoảng cách đường giao thông.
            Buffer không thể hiện vùng ảnh hưởng ô nhiễm.
        </small>
    `;
}

function clearGISBuffer() {
    if (gisBufferCircle && gisMapInstance) {
        gisMapInstance.removeLayer(gisBufferCircle);
    }

    gisBufferCircle = null;
    gisSelectedBufferFeature = null;
    gisBufferLocationIds.clear();

    if (gisMarkersLayer) renderGISMarkers();

    const info = document.getElementById("gisBufferInfo");
    if (info) info.textContent = "Đã xóa vùng đệm.";
}


function handleGISMapClick(event) {
    if (!gisGeoJsonFeatures.length) return;

    // Xóa tuyến đường cũ khi chọn vị trí mới
    clearGISRoute(false);

    let nearest = null;
    let minDistance = Infinity;

    gisGeoJsonFeatures.forEach(feature => {
        const [longitude, latitude] = feature.geometry.coordinates;

        const distance = gisHaversineKm(
            event.latlng.lat,
            event.latlng.lng,
            latitude,
            longitude
        );

        if (distance < minDistance) {
            minDistance = distance;
            nearest = feature;
        }
    });

    if (!nearest) return;

    if (gisMapClickMarker) {
        gisMapInstance.removeLayer(gisMapClickMarker);
    }

    const origin = {
        lat: event.latlng.lat,
        lon: event.latlng.lng
    };

    gisMapClickMarker = L.marker(event.latlng)
        .addTo(gisMapInstance)
        .bindPopup("Vị trí bắt đầu")
        .openPopup();

    const p = nearest.properties;
    const [destLon, destLat] = nearest.geometry.coordinates;

    // Xóa đường chim bay cũ
    if (gisStraightLineLayer) {
        gisMapInstance.removeLayer(gisStraightLineLayer);
        gisStraightLineLayer = null;
    }

    // Vẽ đường thẳng màu đỏ đến điểm quan trắc gần nhất
    gisStraightLineLayer = L.polyline(
        [
            [event.latlng.lat, event.latlng.lng],
            [destLat, destLon]
        ],
        {
            color: "#dc2626",
            weight: 3,
            opacity: 0.95,
            dashArray: "8, 6"
        }
    ).addTo(gisMapInstance);

    gisStraightLineLayer.bindTooltip(
        `Đường chim bay: ${minDistance.toFixed(2)} km`,
        { sticky: true }
    );

    const info = document.getElementById("gisNearestInfo");

    if (info) {
        info.innerHTML = `
            <strong>${escapeHTML(p.name || "Địa điểm gần nhất")}</strong>
            <br>
            Khoảng cách đường chim bay:
            <b>${minDistance.toFixed(2)} km</b>
            <br>
            Location ID: ${escapeHTML(p.location_id)}
            <hr>
            <strong>Chỉ đường đến địa điểm này</strong>
            <p style="font-size:12px;color:#64748b;margin:5px 0 10px;">
                Chọn phương thức di chuyển:
            </p>
            <div class="d-flex gap-2 flex-wrap">
                <button type="button"
                    class="btn btn-success btn-sm"
                    data-gis-route-mode="foot">
                    <i class="bi bi-person-walking"></i> Đi bộ
                </button>
                <button type="button"
                    class="btn btn-primary btn-sm"
                    data-gis-route-mode="car">
                    <i class="bi bi-car-front"></i> Xe máy/ô tô
                </button>
            </div>
            <div id="gisRouteInfo" class="mt-3">
                Chưa tính tuyến đường.
            </div>
        `;

        info.querySelectorAll("[data-gis-route-mode]").forEach(button => {
            button.addEventListener("click", () => {
                const mode = button.dataset.gisRouteMode;

                calculateGISRoute(
                    mode,
                    origin,
                    {
                        lat: destLat,
                        lon: destLon
                    },
                    p.name || "Địa điểm quan trắc"
                );
            });
        });
    }
}


// ==================================================
// GIS ROUTING - OPENSTREETMAP / OSRM
// ==================================================

async function calculateGISRoute(mode, origin, destination, destinationName) {
    const info = document.getElementById("gisRouteInfo");
    if (!info) return;

    const hosts = {
        foot: "https://routing.openstreetmap.de/routed-foot",
        car: "https://routing.openstreetmap.de/routed-car"
    };

    const host = hosts[mode];

    if (!host) return;

    info.textContent = "Đang tính tuyến đường, vui lòng chờ...";

    const start = `${origin.lon},${origin.lat}`;
    const end = `${destination.lon},${destination.lat}`;

    const url =
        `${host}/route/v1/driving/${start};${end}` +
        "?overview=full&geometries=geojson&steps=true";

    try {
        const response = await fetch(url);

        if (!response.ok) {
            throw new Error(`Dịch vụ định tuyến trả về HTTP ${response.status}`);
        }

        const data = await response.json();

        if (data.code !== "Ok" || !data.routes?.length) {
            throw new Error("Không tìm được tuyến đường phù hợp.");
        }

        const route = data.routes[0];

        // Xóa tuyến cũ
        if (gisRouteLayer) {
            gisMapInstance.removeLayer(gisRouteLayer);
        }

        gisRouteLayer = L.layerGroup().addTo(gisMapInstance);

        // Vẽ tuyến đường thực tế
        const routeLine = L.geoJSON(route.geometry, {
            style: {
                color: mode === "foot" ? "#16a34a" : "#2563eb",
                weight: 6,
                opacity: 0.85
            }
        }).addTo(gisRouteLayer);

        // Đánh dấu điểm đến
        L.marker([destination.lat, destination.lon])
            .bindPopup(`<strong>${escapeHTML(destinationName)}</strong>`)
            .addTo(gisRouteLayer);

        // Căn bản đồ vừa tuyến đường
        gisMapInstance.fitBounds(routeLine.getBounds(), {
            padding: [35, 35]
        });

        const distanceKm = route.distance / 1000;
        const durationMin = route.duration / 60;

        const distanceText = distanceKm < 1
            ? `${Math.round(route.distance)} mét`
            : `${distanceKm.toFixed(2)} km`;

        const durationText = durationMin < 1
            ? `${Math.round(route.duration)} giây`
            : `${Math.round(durationMin)} phút`;

        const steps = (route.legs || [])
            .flatMap(leg => leg.steps || []);

        const instructions = steps.map((step, index) => {
            const maneuver = step.maneuver || {};
            const type = maneuver.type || "";
            const modifier = maneuver.modifier || "";
            const road = step.name || "Đường không có tên";

            const actionLabels = {
                depart: "Bắt đầu di chuyển",
                arrive: "Đã đến đích",
                turn: "Rẽ",
                "new name": "Tiếp tục đi",
                "continue": "Tiếp tục đi",
                merge: "Nhập vào",
                "on ramp": "Đi lên đường dẫn",
                "off ramp": "Đi xuống đường dẫn",
                fork: "Tại ngã rẽ",
                roundabout: "Đi vào vòng xuyến",
                rotary: "Đi vào vòng xuyến",
                "end of road": "Đến cuối đường"
            };

            const directionLabels = {
                left: "sang trái",
                right: "sang phải",
                straight: "thẳng",
                "slight left": "chếch trái",
                "slight right": "chếch phải",
                "sharp left": "ngoặt trái",
                "sharp right": "ngoặt phải",
                uturn: "quay đầu"
            };

            const action = actionLabels[type] || "Di chuyển";
            const direction = directionLabels[modifier]
                ? ` ${directionLabels[modifier]}`
                : "";

            const meters = step.distance || 0;
            const stepDistance = meters >= 1000
                ? `${(meters / 1000).toFixed(2)} km`
                : `${Math.round(meters)} m`;

            return `
                <li style="padding:5px 0;">
                    <b>${index + 1}. ${action}${direction}</b>
                    ${escapeHTML(road)}
                    <span style="color:#64748b;">(${stepDistance})</span>
                </li>
            `;
        }).join("");

        info.innerHTML = `
            <div style="padding:10px;background:#f1f5f9;border-radius:8px;">
                <strong>${mode === "foot" ? "🚶 Tuyến đường đi bộ" : "🚗 Tuyến đường xe cơ giới"}</strong>
                <div class="mt-2">
                    Khoảng cách: <b>${distanceText}</b><br>
                    Thời gian dự kiến: <b>${durationText}</b>
                </div>
                <div class="mt-2">
                    Điểm đến: <b>${escapeHTML(destinationName)}</b>
                </div>
            </div>
            <details class="mt-3">
                <summary><b>Hướng dẫn di chuyển từng bước</b></summary>
                <ol style="padding-left:20px;margin-top:10px;">
                    ${instructions || "<li>Không có hướng dẫn chi tiết.</li>"}
                </ol>
            </details>
            <button type="button"
                id="gisClearRoute"
                class="btn btn-outline-secondary btn-sm mt-2">
                Xóa tuyến đường
            </button>
            <small class="d-block mt-2 text-muted">
                Tuyến đường sử dụng dữ liệu OpenStreetMap và dịch vụ OSRM.
                Thời gian là ước tính, không phản ánh giao thông thời gian thực.
            </small>
        `;

        document.getElementById("gisClearRoute")
            ?.addEventListener("click", () => clearGISRoute());

    } catch (error) {
        console.error("GIS routing error:", error);

        info.innerHTML = `
            <div class="text-danger">
                Không thể tìm tuyến đường: ${escapeHTML(error.message)}
            </div>
            <small>
                Bạn có thể thử lại sau hoặc kiểm tra kết nối Internet.
            </small>
        `;
    }
}


function clearGISRoute(clearInfo = true) {
    if (gisRouteLayer && gisMapInstance) {
        gisMapInstance.removeLayer(gisRouteLayer);
    }

    gisRouteLayer = null;

    if (clearInfo) {
        const info = document.getElementById("gisRouteInfo");
        if (info) info.textContent = "Đã xóa tuyến đường.";
    }
}

function gisHaversineKm(lat1, lon1, lat2, lon2) {
    const toRad = value => value * Math.PI / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a = Math.sin(dLat / 2) ** 2 +
        Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) *
        Math.sin(dLon / 2) ** 2;
    return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function updateGISStatistics() {
    const total = gisGeoJsonFeatures.length;
    const recent = gisGeoJsonFeatures.filter(
        feature => getGISFreshness(feature) === "recent"
    ).length;
    const core = gisGeoJsonFeatures.filter(
        feature => feature.properties.project_core_station
    ).length;

    const totalElement = document.getElementById("gisTotalLocations");
    const recentElement = document.getElementById("gisRecentLocations");
    const coreElement = document.getElementById("gisCoreLocations");

    if (totalElement) totalElement.textContent = total;
    if (recentElement) recentElement.textContent = recent;
    if (coreElement) coreElement.textContent = core;
}

function showGISMapError(message) {
    const mapElement = document.getElementById("gisMap");
    if (!mapElement) return;
    mapElement.innerHTML = `
        <div class="gis-map-error">
            <i class="bi bi-exclamation-triangle"></i>
            <strong>Không tải được bản đồ GIS</strong>
            <span>${escapeHTML(message)}</span>
            <small>Kiểm tra backend Flask và file data/gis/stations.geojson.</small>
        </div>
    `;
}


// ==================================================
// GIS ADMINISTRATIVE UNIT DENSITY (WARD/COMMUNE LEVEL)
// Counts station points inside each current administrative polygon.
// This is a point-count choropleth, not a population-normalized density.
async function loadGISWardBoundaries() {
    const info = document.getElementById("gisWardDensityInfo");
    try {
        const response = await fetch(`${API_URL}/gis/boundaries`);
        const payload = await response.json();
        if (!response.ok || !payload.success || !payload.geojson) {
            throw new Error(payload.message || "Không tải được ranh giới hành chính.");
        }
        gisWardBoundaryFeatures = (payload.geojson.features || []).filter(
            feature => feature.geometry &&
                ["Polygon", "MultiPolygon"].includes(feature.geometry.type)
        );
        if (!gisWardBoundaryFeatures.length) {
            throw new Error("GeoJSON không có polygon hợp lệ.");
        }
        if (info) {
            info.innerHTML = `Đã tải <b>${gisWardBoundaryFeatures.length}</b> đơn vị hành chính cấp xã/phường. Nhấn nút phía trên để tính số trạm trong từng đơn vị.`;
        }
    } catch (error) {
        console.warn("GIS boundary layer unavailable:", error);
        if (info) {
            info.innerHTML = `Chưa tải được ranh giới: ${escapeHTML(error.message)}<small>Chạy tools/download_hanoi_ward_boundaries.py rồi khởi động lại Flask.</small>`;
        }
    }
}

function getGISWardName(feature, index) {
    const p = feature.properties || {};
    const keys = ["ten", "name", "NAME_3", "name_3", "ward_name", "ten_xa", "TEN_XA", "adm4_name", "NAME"];
    for (const key of keys) {
        if (p[key] !== undefined && p[key] !== null && String(p[key]).trim()) return String(p[key]);
    }
    return `Đơn vị hành chính ${index + 1}`;
}

function gisPointInRing(point, ring) {
    const x = point[0], y = point[1];
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const xi = ring[i][0], yi = ring[i][1];
        const xj = ring[j][0], yj = ring[j][1];
        const intersects = ((yi > y) !== (yj > y)) &&
            (x < (xj - xi) * (y - yi) / ((yj - yi) || 1e-12) + xi);
        if (intersects) inside = !inside;
    }
    return inside;
}

function gisPointInPolygon(point, polygonCoordinates) {
    if (!polygonCoordinates || !polygonCoordinates.length) return false;
    if (!gisPointInRing(point, polygonCoordinates[0])) return false;
    for (let i = 1; i < polygonCoordinates.length; i++) {
        if (gisPointInRing(point, polygonCoordinates[i])) return false;
    }
    return true;
}

function gisPointInGeometry(point, geometry) {
    if (!geometry) return false;
    if (geometry.type === "Polygon") {
        return gisPointInPolygon(point, geometry.coordinates);
    }
    if (geometry.type === "MultiPolygon") {
        return geometry.coordinates.some(poly => gisPointInPolygon(point, poly));
    }
    return false;
}

function getGISWardStationCounts() {
    return gisWardBoundaryFeatures.map((feature, index) => {
        const count = gisGeoJsonFeatures.reduce((sum, station) => {
            const coords = station.geometry.coordinates;
            return sum + (gisPointInGeometry(coords, feature.geometry) ? 1 : 0);
        }, 0);
        return { feature, name: getGISWardName(feature, index), count };
    });
}

function getGISWardColor(count) {
    if (count === 0) return "#f1f5f9";
    if (count === 1) return "#dbeafe";
    if (count === 2) return "#93c5fd";
    if (count <= 4) return "#3b82f6";
    return "#1e3a8a";
}

function showGISWardDensity() {
    if (!gisMapInstance || !gisWardBoundaryFeatures.length) {
        const info = document.getElementById("gisWardDensityInfo");
        if (info) info.textContent = "Chưa có dữ liệu ranh giới. Hãy tải GeoJSON ranh giới trước.";
        return;
    }

    hideGISWardDensity(false);
    const results = getGISWardStationCounts();
    gisWardBoundaryLayer = L.geoJSON({
        type: "FeatureCollection",
        features: results.map(item => ({
            ...item.feature,
            properties: { ...(item.feature.properties || {}), _gis_station_count: item.count, _gis_ward_name: item.name }
        }))
    }, {
        style: feature => ({
            color: "#334155",
            weight: 1,
            opacity: 0.8,
            fillColor: getGISWardColor(feature.properties._gis_station_count),
            fillOpacity: 0.48
        }),
        onEachFeature: (feature, layer) => {
            const count = feature.properties._gis_station_count;
            const name = feature.properties._gis_ward_name;
            layer.bindPopup(`<strong>${escapeHTML(name)}</strong><br>Số địa điểm quan trắc trong dữ liệu: <b>${count}</b>`);
        }
    }).addTo(gisMapInstance);

    gisWardDensityVisible = true;
    if (gisMarkersLayer) gisMarkersLayer.bringToFront();

    const withStations = results.filter(x => x.count > 0).length;
    const withoutStations = results.length - withStations;
    const totalCounted = results.reduce((sum, x) => sum + x.count, 0);
    const top = [...results].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "vi")).slice(0, 5);
    const topRows = top.map(item => `<tr><td>${escapeHTML(item.name)}</td><td>${item.count}</td></tr>`).join("");
    const info = document.getElementById("gisWardDensityInfo");
    if (info) {
        info.innerHTML = `
            <b>Kết quả phân tích phân bố trạm</b><br>
            Tổng đơn vị hành chính: <b>${results.length}</b><br>
            Có trạm: <b>${withStations}</b><br>
            Chưa ghi nhận trạm: <b>${withoutStations}</b><br>
            Tổng lượt điểm được đếm: <b>${totalCounted}</b>
            <table class="gis-ward-density-table"><tbody>${topRows}</tbody></table>
            <small class="gis-ward-density-note">Đếm điểm OpenAQ nằm trong polygon phường/xã. Không đồng nghĩa với mật độ theo dân số hoặc mức độ ô nhiễm.</small>
        `;
    }
}

function hideGISWardDensity(updateInfo = true) {
    if (gisWardBoundaryLayer && gisMapInstance) {
        gisMapInstance.removeLayer(gisWardBoundaryLayer);
    }
    gisWardBoundaryLayer = null;
    gisWardDensityVisible = false;
    if (updateInfo) {
        const info = document.getElementById("gisWardDensityInfo");
        if (info && gisWardBoundaryFeatures.length) {
            info.textContent = `Đã tải ${gisWardBoundaryFeatures.length} đơn vị hành chính. Lớp mật độ hiện đang ẩn.`;
        }
    }
}


// ==================================================
// GIS V3: SPATIAL COVERAGE GAP ANALYSIS
// Distance is measured from a simple representative point (mean of outer-ring
// vertices) of each ward polygon to the nearest OpenAQ location.
// This is a screening indicator, not a full polygon-to-point minimum distance.
function gisGetOuterRingRepresentativePoint(feature) {
    const geometry = feature.geometry;
    let ring = null;
    if (geometry.type === "Polygon") ring = geometry.coordinates[0];
    if (geometry.type === "MultiPolygon") {
        // Use the largest polygon component's outer ring.
        let largest = null, largestArea = -1;
        geometry.coordinates.forEach(poly => {
            const candidate = poly[0];
            const area = Math.abs(candidate.reduce((sum, point, i) => {
                const next = candidate[(i + 1) % candidate.length];
                return sum + point[0] * next[1] - next[0] * point[1];
            }, 0) / 2);
            if (area > largestArea) { largestArea = area; largest = candidate; }
        });
        ring = largest;
    }
    if (!ring || !ring.length) return null;
    const points = ring.slice(0, -1);
    const lon = points.reduce((sum, p) => sum + p[0], 0) / points.length;
    const lat = points.reduce((sum, p) => sum + p[1], 0) / points.length;
    return [lon, lat];
}

function getGISWardCoverageResults() {
    const threshold = Number(document.getElementById("gisGapThreshold")?.value || 2);
    return gisWardBoundaryFeatures.map((feature, index) => {
        const representative = gisGetOuterRingRepresentativePoint(feature);
        if (!representative) return {
            feature, name: getGISWardName(feature, index), distanceKm: null, threshold, gap: true
        };
        let nearest = null;
        let minDistance = Infinity;
        gisGeoJsonFeatures.forEach(station => {
            const [lon, lat] = station.geometry.coordinates;
            const distance = gisHaversineKm(representative[1], representative[0], lat, lon);
            if (distance < minDistance) { minDistance = distance; nearest = station; }
        });
        return {
            feature,
            name: getGISWardName(feature, index),
            representative,
            distanceKm: minDistance,
            nearest,
            threshold,
            gap: minDistance > threshold
        };
    });
}

function analyzeGISCoverageGaps() {
    const info = document.getElementById("gisCoverageInfo");
    if (!gisWardBoundaryFeatures.length || !gisGeoJsonFeatures.length) {
        if (info) info.textContent = "Cần tải được cả ranh giới hành chính và dữ liệu trạm trước khi phân tích.";
        return;
    }
    clearGISCoverageGaps(false);
    const results = getGISWardCoverageResults();
    const threshold = Number(document.getElementById("gisGapThreshold")?.value || 2);
    const gaps = results.filter(item => item.gap);
    const covered = results.length - gaps.length;

    gisCoverageLayer = L.geoJSON({
        type: "FeatureCollection",
        features: results.map(item => ({
            ...item.feature,
            properties: {
                ...(item.feature.properties || {}),
                _gis_ward_name: item.name,
                _gis_nearest_km: item.distanceKm,
                _gis_gap: item.gap
            }
        }))
    }, {
        style: feature => ({
            color: feature.properties._gis_gap ? "#b45309" : "#166534",
            weight: 1,
            fillColor: feature.properties._gis_gap ? "#f59e0b" : "#86efac",
            fillOpacity: 0.42
        }),
        onEachFeature: (feature, layer) => {
            const distance = feature.properties._gis_nearest_km;
            layer.bindPopup(
                `<strong>${escapeHTML(feature.properties._gis_ward_name)}</strong><br>` +
                `Khoảng cách từ tâm đại diện đến trạm gần nhất: <b>${distance == null ? "Không xác định" : distance.toFixed(2) + " km"}</b><br>` +
                `Ngưỡng cảnh báo: ${threshold} km<br>` +
                `<b>${feature.properties._gis_gap ? "Cần xem xét tăng độ bao phủ" : "Trong ngưỡng phân tích"}</b>`
            );
        }
    }).addTo(gisMapInstance);

    if (gisMarkersLayer) gisMarkersLayer.bringToFront();
    const farthest = [...results].filter(x => x.distanceKm !== null)
        .sort((a, b) => b.distanceKm - a.distanceKm).slice(0, 5);
    const rows = farthest.map(x =>
        `<tr><td>${escapeHTML(x.name)}</td><td>${x.distanceKm.toFixed(2)} km</td></tr>`
    ).join("");

    if (info) {
        info.innerHTML = `
            <b>Kết quả sàng lọc độ bao phủ</b><br>
            Ngưỡng cảnh báo: <b>${threshold} km</b><br>
            Trong ngưỡng: <span class="gis-status-good">${covered}</span> phường/xã<br>
            Vượt ngưỡng: <span class="gis-status-gap">${gaps.length}</span> phường/xã
            <table class="gis-coverage-table">
                <thead><tr><th>5 khu vực xa trạm nhất</th><th>Khoảng cách</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>
            <small class="gis-analysis-note">Khoảng cách được tính từ điểm đại diện lấy bằng trung bình tọa độ đỉnh vòng ngoài của polygon đến trạm OpenAQ gần nhất. Đây là chỉ báo sàng lọc, không phải khoảng cách tối thiểu từ mọi vị trí trong phường/xã.</small>
        `;
    }
}

function clearGISCoverageGaps(resetInfo = true) {
    if (gisCoverageLayer && gisMapInstance) gisMapInstance.removeLayer(gisCoverageLayer);
    gisCoverageLayer = null;
    if (resetInfo) {
        const info = document.getElementById("gisCoverageInfo");
        if (info) info.textContent = "Đã xóa lớp phân tích vùng thiếu trạm.";
    }
}

// ==================================================
// GIS V3: VORONOI SERVICE AREAS
// Uses d3-delaunay in a local equirectangular projection centered on Hanoi.
// Cells are clipped to the station extent bounding box, not the Hanoi boundary.
function showGISVoronoi() {
    const info = document.getElementById("gisVoronoiInfo");
    if (typeof d3 === "undefined" || !d3.Delaunay) {
        if (info) info.textContent = "Không tải được thư viện d3-delaunay. Kiểm tra kết nối Internet/CDN.";
        return;
    }
    if (gisGeoJsonFeatures.length < 3 || !gisMapInstance) {
        if (info) info.textContent = "Cần ít nhất 3 địa điểm quan trắc để tạo Voronoi.";
        return;
    }
    clearGISVoronoi(false);

    const lat0 = gisGeoJsonFeatures.reduce((sum, f) => sum + f.geometry.coordinates[1], 0) / gisGeoJsonFeatures.length;
    const cosLat = Math.cos(lat0 * Math.PI / 180);
    const projected = gisGeoJsonFeatures.map(feature => {
        const [lon, lat] = feature.geometry.coordinates;
        return [(lon - 105.8) * cosLat, lat - 21.0];
    });

    const xs = projected.map(p => p[0]), ys = projected.map(p => p[1]);
    const pad = 0.08;
    const bounds = [
        Math.min(...xs) - pad, Math.min(...ys) - pad,
        Math.max(...xs) + pad, Math.max(...ys) + pad
    ];
    const delaunay = d3.Delaunay.from(projected);
    const voronoi = delaunay.voronoi(bounds);

    const features = gisGeoJsonFeatures.map((station, index) => {
        const polygon = voronoi.cellPolygon(index);
        if (!polygon || polygon.length < 4) return null;
        const coordinates = polygon.map(([x, y]) => [
            x / cosLat + 105.8,
            y + 21.0
        ]);
        return {
            type: "Feature",
            properties: {
                station_name: station.properties.name || `Trạm ${index + 1}`,
                location_id: station.properties.location_id,
                project_core_station: Boolean(station.properties.project_core_station)
            },
            geometry: { type: "Polygon", coordinates: [coordinates] }
        };
    }).filter(Boolean);

    gisVoronoiLayer = L.geoJSON({
        type: "FeatureCollection",
        features
    }, {
        style: feature => ({
            color: feature.properties.project_core_station ? "#6d28d9" : "#475569",
            weight: feature.properties.project_core_station ? 2 : 1,
            fillColor: feature.properties.project_core_station ? "#c4b5fd" : "#60a5fa",
            fillOpacity: 0.16
        }),
        onEachFeature: (feature, layer) => {
            layer.bindPopup(
                `<strong>Vùng gần trạm</strong><br>${escapeHTML(feature.properties.station_name)}<br>` +
                `Location ID: ${escapeHTML(feature.properties.location_id)}`
            );
        }
    }).addTo(gisMapInstance);

    if (gisMarkersLayer) gisMarkersLayer.bringToFront();
    if (info) {
        info.innerHTML = `Đã tạo <b>${features.length}</b> vùng Voronoi, mỗi vùng đại diện khu vực gần một địa điểm OpenAQ nhất theo khoảng cách Euclidean trên phép chiếu cục bộ. <small class="gis-analysis-note">Các ô được cắt theo khung bao tọa độ trạm, chưa cắt theo ranh giới Hà Nội. Đây là vùng gần nhất theo mô hình hình học, không phải vùng phục vụ chính thức hay vùng ảnh hưởng ô nhiễm.</small>`;
    }
}

function clearGISVoronoi() {
    if (gisVoronoiLayer && gisMapInstance) gisMapInstance.removeLayer(gisVoronoiLayer);
    gisVoronoiLayer = null;
    const info = document.getElementById("gisVoronoiInfo");
    if (info) info.textContent = "Đã xóa lớp Voronoi.";
}
