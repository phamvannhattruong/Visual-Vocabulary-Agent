const byId = (id) => document.getElementById(id);
const video = byId("video");
const sourceInput = byId("source");
const editor = byId("editor");
const ipa = byId("ipa");
const speaker = byId("speaker");
const word = byId("word");
const timeline = byId("timeline");
const track = byId("timeline-track");
const rail = byId("timeline-rail");
const selection = byId("timeline-selection");
const fields = byId("fields");
const markStart = byId("mark-start");
const exportButton = byId("export");
const durationMs = () => Math.floor(video.duration * 1000);

let sourceFile;
let sourceURL;
let storageKey;
let segments = [];
let editingId;
let startMs;
let endMs;
let drag;
let previewEnd;
let loaded = false;
let soundListReady = false;
let exporting = false;

function message(text, error = false) {
  const status = byId("status");
  status.textContent = text;
  status.dataset.error = String(error);
}

function updateControls() {
  const hasRange = Boolean(markedRange());
  sourceInput.disabled = exporting;
  timeline.hidden = !loaded;
  timeline.disabled = !loaded || exporting;
  fields.disabled = !hasRange || !soundListReady || exporting;
  byId("range-hint").hidden = hasRange;
  byId("speed").disabled = !loaded;
  exportButton.disabled = !loaded || !segments.length || exporting;
  byId("cancel-edit").hidden = !editingId;
  byId("save").textContent = editingId ? "Cập nhật đoạn" : "Lưu đoạn";
  for (const button of byId("segments").querySelectorAll("button")) {
    button.disabled = !loaded || exporting;
  }
}

function persist() {
  try {
    localStorage.setItem(storageKey, JSON.stringify({ segments, speaker: speaker.value.trim() }));
    return true;
  } catch {
    return false;
  }
}

function formatTime(ms) {
  const minutes = Math.floor(ms / 60_000);
  const seconds = String(Math.floor(ms / 1000) % 60).padStart(2, "0");
  const fraction = String(ms % 1000).padStart(3, "0");
  return `${minutes}:${seconds}.${fraction}`;
}

function clearMarks() {
  editingId = undefined;
  startMs = undefined;
  endMs = undefined;
  drag = undefined;
  ipa.value = "";
  word.value = "";
  renderTimeline();
  updateControls();
}

function action(label, handler, description) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.setAttribute("aria-label", description);
  button.addEventListener("click", handler);
  return button;
}

function renderSegments() {
  const body = byId("segments");
  body.replaceChildren();
  for (const segment of segments) {
    const row = body.insertRow();
    const symbol = `/${segment.ipa}/`;
    const times = `${formatTime(segment.start_ms)} → ${formatTime(segment.end_ms)}`;
    const label = `${symbol} ${times}`;
    for (const value of [symbol, segment.word || "—", segment.speaker_id]) {
      row.insertCell().textContent = value;
    }
    const timeCell = row.insertCell();
    timeCell.className = "time";
    timeCell.textContent = times;
    const controls = document.createElement("div");
    controls.className = "actions";
    controls.append(
      action("Nghe", () => playRange(segment), `Nghe đoạn ${label}`),
      action("Sửa", () => {
        editingId = segment.segment_id;
        ipa.value = segment.ipa;
        speaker.value = segment.speaker_id;
        word.value = segment.word;
        startMs = segment.start_ms;
        endMs = segment.end_ms;
        previewEnd = undefined;
        video.pause();
        video.currentTime = segment.start_ms / 1000;
        renderTimeline();
        updateControls();
        ipa.focus();
      }, `Sửa đoạn ${label}`),
      action("Xóa", (event) => {
        if (!window.confirm(`Xóa đoạn ${label}?`)) return;
        const focusRow = event.currentTarget.closest("tr").rowIndex - 1;
        segments = segments.filter((item) => item.segment_id !== segment.segment_id);
        if (editingId === segment.segment_id) clearMarks();
        const saved = persist();
        renderSegments();
        (body.rows[Math.min(focusRow, body.rows.length - 1)]?.querySelector("button") || markStart).focus();
        message(saved ? "Đã xóa đoạn." : "Đã xóa đoạn trong phiên này. Trình duyệt không lưu được thay đổi.", !saved);
      }, `Xóa đoạn ${label}`),
    );
    row.insertCell().append(controls);
  }
  const uniqueSounds = new Set(segments.map((segment) => segment.ipa)).size;
  byId("count").textContent = segments.length ? `${segments.length} đoạn · ${uniqueSounds}/44 âm` : "";
  byId("table-wrap").hidden = segments.length === 0;
  byId("segments-empty").hidden = segments.length > 0;
  updateControls();
}

function markedRange() {
  if (!loaded || !Number.isInteger(startMs) || !Number.isInteger(endMs) ||
      startMs < 0 || endMs <= startMs || endMs > durationMs()) return null;
  return { start_ms: startMs, end_ms: endMs };
}

function timelinePercent(ms) {
  return loaded ? `${Math.min(100, Math.max(0, ms / durationMs() * 100))}%` : "0%";
}

function renderPlayhead() {
  rail.style.setProperty("--playhead", timelinePercent(Math.round(video.currentTime * 1000)));
}

function renderTimeline(first = startMs, last = endMs) {
  byId("start-time").textContent = first === undefined ? "—" : formatTime(first);
  byId("end-time").textContent = last === undefined ? "—" : formatTime(last);
  selection.hidden = first === undefined && last === undefined;
  const left = first ?? last ?? 0;
  const right = last ?? left;
  selection.style.setProperty("--range-start", timelinePercent(left));
  selection.style.setProperty("--range-end", timelinePercent(Math.max(left, right)));
  renderPlayhead();
}

function finishSelection() {
  renderTimeline();
  updateControls();
  if (markedRange()) {
    message(`Đã chọn đoạn ${formatTime(startMs)} đến ${formatTime(endMs)}. Chọn âm IPA để tiếp tục.`);
    if (!fields.disabled) ipa.focus();
  } else if (startMs !== undefined && endMs !== undefined) {
    message("Hãy đặt mốc kết thúc sau mốc bắt đầu.", true);
  } else {
    const placedStart = startMs !== undefined;
    message(`Đã đặt mốc ${placedStart ? "bắt đầu" : "kết thúc"} tại ${formatTime(startMs ?? endMs)}. Đặt mốc ${placedStart ? "kết thúc" : "bắt đầu"} để tiếp tục.`);
  }
}

function mark(isStart) {
  if (!loaded || exporting) return;
  previewEnd = undefined;
  const timestampMs = Math.min(Math.round(video.currentTime * 1000), durationMs());
  if (isStart) startMs = timestampMs;
  else endMs = timestampMs;
  finishSelection();
}

function seekOnTimeline(event) {
  const { left, width } = rail.getBoundingClientRect();
  const fraction = Math.min(1, Math.max(0, (event.clientX - left) / width));
  const position = Math.round(fraction * durationMs());
  video.currentTime = position / 1000;
  return position;
}

track.addEventListener("pointerdown", (event) => {
  if (!loaded || exporting || drag || event.button !== 0) return;
  previewEnd = undefined;
  video.pause();
  track.setPointerCapture(event.pointerId);
  drag = { id: event.pointerId, anchor: seekOnTimeline(event) };
});
track.addEventListener("pointermove", (event) => {
  if (drag?.id !== event.pointerId || !loaded || exporting) return;
  const position = seekOnTimeline(event);
  renderTimeline(Math.min(drag.anchor, position), Math.max(drag.anchor, position));
});
track.addEventListener("pointerup", (event) => {
  if (drag?.id !== event.pointerId) return;
  const { anchor } = drag;
  drag = undefined;
  if (!loaded || exporting) {
    renderTimeline();
    return;
  }
  const position = seekOnTimeline(event);
  if (anchor === position) {
    renderTimeline();
    return;
  }
  startMs = Math.min(anchor, position);
  endMs = Math.max(anchor, position);
  finishSelection();
});
track.addEventListener("lostpointercapture", (event) => {
  if (drag?.id !== event.pointerId) return;
  drag = undefined;
  renderTimeline();
});

function endPreview(timestamp) {
  if (previewEnd !== undefined && timestamp >= previewEnd) {
    video.pause();
    previewEnd = undefined;
  }
}

let frameCallback;
function checkPreviewFrame(_now, metadata) {
  frameCallback = undefined;
  endPreview(metadata.mediaTime);
  if (previewEnd !== undefined) {
    frameCallback = video.requestVideoFrameCallback(checkPreviewFrame);
  }
}

async function playRange(range) {
  if (!range) return;
  video.pause();
  video.currentTime = range.start_ms / 1000;
  previewEnd = range.end_ms / 1000;
  try {
    await video.play();
    if (previewEnd !== undefined && frameCallback === undefined && video.requestVideoFrameCallback) {
      frameCallback = video.requestVideoFrameCallback(checkPreviewFrame);
    }
  } catch {
    previewEnd = undefined;
    message("Không phát được đoạn đã chọn. Hãy thử phát video bằng nút của trình phát.", true);
  }
}

video.addEventListener("timeupdate", () => {
  endPreview(video.currentTime);
  renderPlayhead();
});
video.addEventListener("seeking", renderPlayhead);
video.addEventListener("ended", () => { previewEnd = undefined; });
video.addEventListener("loadedmetadata", () => {
  loaded = Number.isFinite(video.duration) && durationMs() > 0;
  if (!loaded) message("Không xác định được thời lượng. Hãy chọn file MP4 hoặc WebM.", true);
  byId("source-info").textContent = loaded
    ? `${sourceFile.name} · ${formatTime(durationMs())}`
    : "";
  renderTimeline();
  updateControls();
});
video.addEventListener("error", () => {
  if (!sourceFile) return;
  loaded = false;
  updateControls();
  message("Trình duyệt không đọc được video. Hãy thử file MP4 (H.264) hoặc WebM.", true);
});
sourceInput.addEventListener("change", () => {
  const file = sourceInput.files[0];
  if (!file) return;
  sourceFile = file;
  loaded = false;
  previewEnd = undefined;
  video.pause();
  if (frameCallback !== undefined) {
    video.cancelVideoFrameCallback(frameCallback);
    frameCallback = undefined;
  }
  if (sourceURL) URL.revokeObjectURL(sourceURL);
  sourceURL = URL.createObjectURL(file);
  storageKey = `mouth-dataset-v1:${JSON.stringify([file.name, file.size, file.lastModified])}`;
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(storageKey)) || {};
    message("");
  } catch {
    message("Không đọc được bản tự lưu của video trong trình duyệt.", true);
  }
  segments = Array.isArray(saved.segments) ? saved.segments : [];
  speaker.value = saved.speaker || "speaker-01";
  clearMarks();
  byId("source-info").textContent = "";
  byId("video-empty").hidden = true;
  video.hidden = false;
  video.src = sourceURL;
  video.playbackRate = Number(byId("speed").value);
  renderSegments();
});

byId("speed").addEventListener("change", (event) => { video.playbackRate = Number(event.target.value); });
markStart.addEventListener("click", () => mark(true));
byId("mark-end").addEventListener("click", () => mark(false));
byId("preview").addEventListener("click", () => playRange(markedRange()));
byId("cancel-edit").addEventListener("click", () => {
  clearMarks();
  markStart.focus();
});
document.addEventListener("keydown", (event) => {
  if (!loaded || exporting || event.repeat || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.closest?.("input, select, textarea, [contenteditable]")) return;
  if (event.key !== "[" && event.key !== "]") return;
  event.preventDefault();
  mark(event.key === "[");
});

editor.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!loaded || exporting) return;
  const range = markedRange();
  if (!range || !ipa.value) return;
  const speakerId = speaker.value.trim();
  if (!speakerId) {
    message("Hãy nhập mã người nói.", true);
    speaker.focus();
    return;
  }
  const segment = {
    ...range, ipa: ipa.value, word: word.value.trim(), speaker_id: speakerId,
    segment_id: editingId || crypto.randomUUID(),
  };
  const existing = segments.findIndex((item) => item.segment_id === segment.segment_id);
  if (existing >= 0) segments[existing] = segment;
  else segments.push(segment);
  segments.sort((left, right) => left.start_ms - right.start_ms);
  const saved = persist();
  clearMarks();
  renderSegments();
  markStart.focus();
  message(saved ? `Đã lưu đoạn /${segment.ipa}/.` : "Đã giữ đoạn trong phiên này. Hãy xuất ZIP trước khi đóng trang.", !saved);
});

exportButton.addEventListener("click", async () => {
  exporting = true;
  updateControls();
  const formData = new FormData();
  formData.append("video", sourceFile);
  formData.append("annotations", JSON.stringify({ segments }));
  message(`Đang trích khẩu hình từ ${segments.length} đoạn. Lần đầu có thể cần tải mô hình MediaPipe.`);
  try {
    const response = await fetch("/api/export", { method: "POST", body: formData });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(error?.detail || "Không thể trích dữ liệu. Hãy thử lại.");
    }
    const archiveURL = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = archiveURL;
    link.download = "mouth_dataset.zip";
    link.click();
    setTimeout(() => URL.revokeObjectURL(archiveURL), 1000);
    const empty = Number(response.headers.get("X-Empty-Segments"));
    message(empty
      ? `Đã xuất ZIP. Có ${empty} đoạn không theo dõi được môi. Hãy kiểm tra các đoạn có tracked_frames = 0 trong CSV.`
      : `Đã xuất ZIP với ${response.headers.get("X-Tracked-Frames")} khung theo dõi được môi.`);
  } catch (error) {
    message(error.message || "Không thể kết nối công cụ cục bộ.", true);
  } finally {
    exporting = false;
    updateControls();
  }
});

try {
  const response = await fetch("/api/sounds");
  if (!response.ok) throw new Error();
  for (const [label, symbols] of Object.entries(await response.json())) {
    const group = document.createElement("optgroup");
    group.label = label;
    for (const symbol of symbols) group.append(new Option(`/${symbol}/`, symbol));
    ipa.append(group);
  }
  soundListReady = true;
  updateControls();
} catch {
  message("Không tải được danh sách IPA. Hãy tải lại trang.", true);
}
