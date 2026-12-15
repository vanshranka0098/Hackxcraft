const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "\u0026", "<": "\u003c", ">": "\u003e", '"': "\u0022", "'": "\u0027",
}[character]));
let sessionId = null;
let statusTimer = null;
let startInProgress = false;
let detectionMode = "camera";

function setStatus(value, message = "") {
    $("status").textContent = value.replaceAll("_", " ").toUpperCase();
    $("status").className = `status ${value}`;
    $("message").textContent = message;
    $("message").classList.toggle("error", value === "error");
}

async function api(url, options = {}) {
    const response = await fetch(url, options);
    let data = {};
    try {
        data = await response.json();
    } catch (_) {
        // The error below includes the HTTP status when the server does not return JSON.
    }
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
}

function renderEvents(events) {
    const body = $("event-body");
    if (!events.length) {
        body.innerHTML = '<tr><td colspan="6">No events yet</td></tr>';
        return;
    }
    body.innerHTML = events.map((event) => {
        const artifact = event.artifact ? `<a href="/api/sessions/${sessionId}/files/detections/${event.artifact}" target="_blank">JSON</a>` : "—";
        return `<tr><td>${new Date(event.detected_at).toLocaleString()}</td><td>${event.class_name}</td><td>${Math.round(event.confidence * 100)}%</td><td>${event.track_id}</td><td>[${event.box.join(", ")}]</td><td>${artifact}</td></tr>`;
    }).join("");
}

function renderSessions(sessions) {
    const body = $("session-body");
    if (!sessions.length) {
        body.innerHTML = '<tr><td colspan="5">No stored sessions</td></tr>';
        return;
    }
    body.innerHTML = sessions.map((item) => {
        const source = item.source_type === "video_upload"
            ? `MP4: ${item.original_filename || "video"}`
            : `Camera ${item.source}`;
        return `<tr><td><code>${escapeHtml(item.session_id)}</code></td><td>${escapeHtml(source)}</td><td>${new Date(item.created_at).toLocaleString()}</td><td>${escapeHtml(item.status)}</td><td>${item.counters?.detection_events || 0}</td><td><button data-delete="${escapeHtml(item.session_id)}">Delete</button></td></tr>`;
    }).join("");
    body.querySelectorAll("[data-delete]").forEach((button) => button.addEventListener("click", async () => {
        if (!confirm(`Delete session ${button.dataset.delete} and all its files?`)) return;
        await api(`/api/sessions/${button.dataset.delete}`, { method: "DELETE" });
        loadSessions();
    }));
}

async function loadSessions() {
    const data = await api("/api/sessions");
    renderSessions(data.sessions);
}

async function refreshStatus() {
    if (!sessionId) return;
    try {
        const data = await api(`/api/sessions/${sessionId}`);
        $("detections").textContent = data.runtime.current_detections ?? 0;
        $("events").textContent = data.runtime.detection_events ?? 0;
        $("fps").textContent = (data.runtime.fps ?? 0).toFixed(1);
        $("frames").textContent = data.runtime.frames_processed ?? 0;
        setStatus(data.runtime.status || data.status, data.runtime.error || "");
        if (["completed", "stopped", "error"].includes(data.runtime.status)) {
            $("stop").disabled = true;
            clearInterval(statusTimer);
        }
        const events = await api(`/api/sessions/${sessionId}/detections`);
        renderEvents(events.detections);
    } catch (error) {
        setStatus("error", error.message);
    }
}

function setMode(mode) {
    detectionMode = mode;
    const isCamera = mode === "camera";
    $("camera-mode").classList.toggle("active", isCamera);
    $("upload-mode").classList.toggle("active", !isCamera);
    $("camera-mode").setAttribute("aria-pressed", String(isCamera));
    $("upload-mode").setAttribute("aria-pressed", String(!isCamera));
    $("camera-field").classList.toggle("hidden", !isCamera);
    $("video-field").classList.toggle("hidden", isCamera);
    $("file-info").classList.toggle("hidden", isCamera || !$("video-file").files.length);
    $("confidence-hint").textContent = isCamera
        ? "Live camera uses the selected confidence."
        : "MP4 upload uses a recall-oriented threshold automatically to find more potholes.";
    $("start").textContent = isCamera ? "Start session" : "Upload and detect";
}

function showSelectedFile() {
    const file = $("video-file").files[0];
    $("file-info").classList.toggle("hidden", !file);
    if (file) {
        const size = file.size < 1024 * 1024
            ? `${(file.size / 1024).toFixed(1)} KB`
            : `${(file.size / (1024 * 1024)).toFixed(1)} MB`;
        $("file-info").textContent = `${file.name} (${size})`;
    }
}

async function startSession() {
    if (startInProgress) return;
    startInProgress = true;

    const confidence = Number($("confidence").value);
    if (!Number.isFinite(confidence) || confidence <= 0 || confidence > 1) {
        setStatus("error", "Confidence must be greater than 0 and at most 1");
        startInProgress = false;
        return;
    }

    let requestOptions;
    if (detectionMode === "camera") {
        const sourceValue = $("source").value.trim();
        const source = Number(sourceValue);
        if (!sourceValue || !Number.isInteger(source) || source < 0) {
            setStatus("error", "Camera index must be a whole number greater than or equal to 0");
            startInProgress = false;
            return;
        }
        const payload = { source: sourceValue, confidence };
        if ($("model").value.trim()) payload.model_path = $("model").value.trim();
        requestOptions = {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        };
    } else {
        const file = $("video-file").files[0];
        if (!file) {
            setStatus("error", "Choose an MP4 video to upload");
            startInProgress = false;
            return;
        }
        if (!file.name.toLowerCase().endsWith(".mp4") || (file.type && file.type !== "video/mp4")) {
            setStatus("error", "Choose a valid MP4 video (video/mp4)");
            startInProgress = false;
            return;
        }
        const payload = new FormData();
        payload.append("video", file);
        payload.append("confidence", String(confidence));
        if ($("model").value.trim()) payload.append("model_path", $("model").value.trim());
        requestOptions = { method: "POST", body: payload };
    }

    const startButton = $("start");
    startButton.disabled = true;
    const originalText = detectionMode === "camera" ? "Start session" : "Upload and detect";
    startButton.textContent = detectionMode === "camera" ? "Starting…" : "Uploading…";
    setStatus(detectionMode === "camera" ? "starting" : "uploading", detectionMode === "camera" ? "Starting session…" : "Uploading video…");
    try {
        const endpoint = detectionMode === "camera" ? "/api/sessions" : "/api/videos";
        const data = await api(endpoint, requestOptions);
        sessionId = data.session_id;
        $("session-id").textContent = sessionId;
        $("video").src = `/video_feed?session_id=${encodeURIComponent(sessionId)}&t=${Date.now()}`;
        $("video").classList.add("live");
        $("placeholder").style.display = "none";
        $("stop").disabled = false;
        setStatus("running", detectionMode === "camera" ? "Session started" : "Video uploaded; detection started");
        clearInterval(statusTimer);
        statusTimer = setInterval(refreshStatus, 1000);
        await loadSessions();
    } catch (error) {
        setStatus("error", error.message);
    } finally {
        startButton.disabled = false;
        startButton.textContent = originalText;
        startInProgress = false;
    }
}

$("camera-mode").addEventListener("click", () => setMode("camera"));
$("upload-mode").addEventListener("click", () => setMode("upload"));
$("video-file").addEventListener("change", showSelectedFile);
$("start").addEventListener("click", startSession);
$("start-form").addEventListener("submit", (event) => {
    event.preventDefault();
    startSession();
});

$("stop").addEventListener("click", async () => {
    if (!sessionId) return;
    $("stop").disabled = true;
    try {
        await api(`/api/sessions/${sessionId}/stop`, { method: "POST" });
        $("video").classList.remove("live");
        $("placeholder").style.display = "block";
        setStatus("stopped", "Session stopped; evidence is saved");
        await loadSessions();
    } catch (error) {
        setStatus("error", error.message);
    }
});

loadSessions().catch((error) => setStatus("error", error.message));
