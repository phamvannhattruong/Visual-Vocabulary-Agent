const byId = id => document.getElementById(id);
const preview = byId('preview');
const notice = byId('notice');
const groups = document.querySelectorAll('.phonemes');
const saveDebug = byId('save-debug');
const download = byId('download-clip');
const initialMessage = notice.textContent;
let stream, recording, clip, interval;
let generation = 0;
let blob, request;
const supported = new Set(document.querySelector('.practice').dataset.targets.split(' '));
const target = () => byId('symbol').textContent.replaceAll('/', '');
const canAssess = () => supported.has(target());
const unsupported = 'Âm này chỉ hỗ trợ tự luyện. Chọn một âm có gạch chân để đánh giá.';

function show(state, message) {
    const busy = ['loading', 'recording', 'saving', 'assessing'].includes(state);
    byId('standby').hidden = !['idle', 'loading'].includes(state);
    byId('camera').disabled = busy;
    byId('live').hidden = !['ready', 'recording'].includes(state);
    byId('off').hidden = busy;
    byId('timer').classList.toggle('recording', state === 'recording');
    byId('timer').textContent = busy ? 'Đang ghi 00:00' : 'Xem trước';
    byId('start').disabled = busy;
    byId('start').querySelector('span').textContent = clip ? 'Ghi lại' : 'Bắt đầu ghi';
    byId('stop').disabled = state !== 'recording';
    byId('assess').disabled = state !== 'review' || !canAssess();
    byId('assess').setAttribute('aria-busy', String(state === 'assessing'));
    byId('assess').querySelector('span').textContent = state === 'assessing' ? 'Đang xử lý…' : 'Đánh giá';
    document.querySelectorAll('.picker fieldset').forEach(group => group.disabled = busy);
    byId('recording-tools').hidden = !clip;
    if (saveDebug) {
        byId('debug-option').hidden = !canAssess();
        saveDebug.disabled = busy || !clip;
    }
    notice.textContent = message;
}

function releaseCamera() {
    clearInterval(interval);
    stream?.getTracks().forEach(track => track.stop());
    stream = null;
    preview.srcObject = null;
}

function clearClip() {
    request?.abort();
    blob = null;
    download.removeAttribute('href');
    if (saveDebug) {
        saveDebug.checked = false;
        byId('debug-status').textContent = '';
    }
    byId('assessment').hidden = true;
    if (!clip) return;
    preview.pause();
    preview.removeAttribute('src');
    preview.controls = false;
    preview.load();
    URL.revokeObjectURL(clip);
    clip = null;
}

function reset(message = initialMessage) {
    generation++;
    releaseCamera();
    clearClip();
    show('idle', message);
}

function stop() {
    if (recording?.state !== 'recording') return;
    clearInterval(interval);
    show('saving', 'Đang chuẩn bị video…');
    recording.stop();
}

async function start(capture) {
    const current = ++generation;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        show('idle', 'Hãy mở trang bằng HTTPS hoặc localhost trên trình duyệt hỗ trợ ghi hình.');
        return;
    }
    try {
        if (!stream) {
            preview.pause();
            show('loading', 'Hãy cho phép truy cập camera và micro để luyện phát âm.');
            const input = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30, max: 30 } }, audio: true
            });
            if (current !== generation) {
                input.getTracks().forEach(track => track.stop());
                return;
            }
            stream = input;
            for (const track of stream.getTracks()) {
                track.onended = () => {
                    if (stream === input) reset('Camera hoặc micro bị ngắt. Hãy kết nối rồi thử lại.');
                };
            }
            clearClip();
            preview.muted = true;
            preview.srcObject = stream;
            await preview.play();
            if (current !== generation) return;
        }
        if (!capture) {
            show('ready', 'Đặt khuôn mặt ở giữa khung hình rồi nhấn Bắt đầu ghi.');
            return;
        }
        const chunks = [];
        const recorder = new MediaRecorder(stream);
        recording = recorder;
        recorder.ondataavailable = event => {
            if (event.data.size) chunks.push(event.data);
        };
        recorder.onerror = () => {
            if (current === generation) reset('Không thể ghi hình. Hãy thử lại.');
        };
        recorder.onstop = () => {
            if (current !== generation) return;
            releaseCamera();
            if (!chunks.length) {
                reset('Chưa ghi được video. Hãy thử ghi lâu hơn.');
                return;
            }
            blob = new Blob(chunks, { type: chunks[0].type });
            clip = URL.createObjectURL(blob);
            download.href = clip;
            const extension = blob.type.includes('mp4') ? 'mp4' : 'webm';
            download.download = 'VVA_' + target() + '_' + Date.now() + '.' + extension;
            preview.src = clip;
            preview.muted = false;
            preview.controls = true;
            show('review', canAssess() ? 'Xem lại hoặc nhấn Đánh giá. Ghi lại hoặc đổi âm sẽ xóa bản ghi này.' : unsupported);
        };
        recorder.start();
        show('recording', 'Phát âm rồi nhấn Kết thúc. Bản ghi tự dừng sau 10 giây.');
        const began = Date.now();
        interval = setInterval(() => {
            const seconds = Math.floor((Date.now() - began) / 1000);
            if (seconds >= 10) return stop();
            const pad = n => String(n).padStart(2, '0');
            byId('timer').textContent = 'Đang ghi ' + pad(Math.floor(seconds / 60)) + ':' + pad(seconds % 60);
        }, 500);
    } catch (error) {
        if (current !== generation) return;
        releaseCamera();
        show(clip ? 'review' : 'idle', error.name === 'NotAllowedError'
            ? 'Hãy cấp quyền camera và micro trong trình duyệt rồi thử lại.'
            : 'Không thể ghi hình. Hãy kiểm tra camera và micro rồi thử lại.');
    }
}

sounds.forEach(([kind, symbol, label, example, tip], index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = symbol;
    const available = supported.has(symbol.replaceAll('/', ''));
    button.classList.toggle('supported', available);
    button.title = example + (available ? ' · Có đánh giá' : ' · Tự luyện');
    button.setAttribute('aria-label', symbol + (available ? ' có đánh giá' : ' tự luyện'));
    button.setAttribute('aria-pressed', 'false');
    button.addEventListener('click', () => {
        if (button.getAttribute('aria-pressed') === 'true') return;
        if (clip) reset();
        document.querySelector('.picker [aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
        button.setAttribute('aria-pressed', 'true');
        byId('symbol').textContent = symbol;
        byId('example').textContent = example;
        byId('tip').textContent = tip;
        notice.textContent = available ? initialMessage : unsupported;
    });
    groups[kind === 'consonant' ? 2 : index < 12 ? 0 : 1].append(button);
    if (!index) button.click();
});

byId('camera').onclick = () => start(false);
byId('off').onclick = () => reset();
byId('start').onclick = () => start(true);
byId('stop').onclick = stop;
const retryTips = {
    multiple_faces: 'Chỉ để một khuôn mặt trong khung hình rồi ghi lại.',
    tracking_gap: 'Hình ảnh bị gián đoạn. Giữ camera ổn định và ghi lại trong 2–3 giây.',
    gap_near_closure: 'Chưa thấy rõ lúc hai môi khép. Hãy ghi lại cả lúc khép và mở môi.',
    no_face: 'Chưa thấy khuôn mặt. Hãy nhìn thẳng vào camera và tăng ánh sáng.',
    too_few_frames: 'Đoạn ghi quá ngắn. Hãy ghi lại khoảng 2–3 giây.',
    no_visible_motion: 'Chưa thấy môi chuyển động rõ. Hãy ghi lại từ trước khi phát âm.',
    no_visible_opening: 'Chưa thấy môi mở. Hãy ghi cả lúc bắt đầu và kết thúc âm.',
    low_tracking_coverage: 'Không theo dõi được môi liên tục. Hãy giữ một khuôn mặt rõ trong khung hình.',
    head_turned: 'Khuôn mặt đang quay nghiêng hoặc cúi quá nhiều. Hãy nhìn thẳng vào camera rồi ghi lại.',
};

const feedback = {
    record_closure: ['Chưa thấy rõ lúc hai môi chạm nhau.', 'Nhìn thẳng vào camera và ghi từ trước khi khép môi.'],
    record_full_release: ['Đã thấy môi khép nhưng chưa thấy rõ lúc mở lại.', 'Ghi thêm cả lúc hai môi bật mở trở lại.'],
    sustained: ['Hai môi khép gần như suốt đoạn ghi.', 'Nghe lại để kiểm tra âm ngân.'],
    hold: ['Thời gian khép môi đang hơi ngắn.', 'Hãy giữ hai môi khép lâu hơn một chút khi ngân âm /m/.'],
    released: ['Đã thấy hai môi khép rồi bật mở rõ ràng.', 'Xem lại thời điểm môi mở trong video.'],
    closed: ['Đã thấy hai môi khép rõ ràng.', 'Nghe lại để kiểm tra âm ngân.'],
    spread: ['Miệng đang hơi hẹp.', 'Hãy kéo nhẹ hai khóe môi sang hai bên như khi mỉm cười.'],
    relax: ['Môi đang chúm hơi nhiều.', 'Hãy thả lỏng môi, giảm chúm môi và mỉm cười nhẹ.'],
    round: ['Môi chưa đủ tròn.', 'Hãy chu và làm tròn môi hơn một chút khi giữ âm.'],
    open: ['Miệng mở chưa đủ rộng.', 'Hãy hạ hàm nhẹ để mở miệng rộng hơn.'],
    review_shape: ['Dáng môi cần điều chỉnh thêm.', 'Hãy điều chỉnh độ mở và độ rộng miệng theo từng gợi ý bên dưới.'],
    review_motion: ['Nhịp chuyển động môi chưa rõ.', 'Hãy thực hiện động tác khép và mở môi dứt khoát hơn.'],
};

function renderAssessment(data) {
    const items = data.comparisons;
    const expected = '/' + data.target_ipa + '/';
    byId('result-title').textContent = 'Khẩu hình ' + expected;
    const [observation, tip] = feedback[data.assessment?.feedback_code] ?? [
        'Khẩu hình khá ổn định cho âm ' + expected + '.',
        byId('tip').textContent,
    ];
    byId('prediction').textContent = observation;
    byId('guidance').textContent = tip;
    const audioEval = data.audio_assessment;
    const audioFeedback = byId('audio-feedback');
    if (audioFeedback) {
        if (audioEval?.fusion_message) {
            audioFeedback.textContent = audioEval.fusion_message;
            audioFeedback.hidden = false;
        } else {
            audioFeedback.textContent = '';
            audioFeedback.hidden = true;
        }
    }
    const audio = ['p', 'b'].includes(data.target_ipa)
        ? ' Cần nghe âm thanh để phân biệt /p/ và /b/.'
        : data.target_ipa === 'm' ? ' Cần nghe âm thanh để xác nhận âm ngân.' : '';
    byId('scope').textContent = audioEval?.status === 'evaluated'
        ? 'Đã kết hợp so sánh khẩu hình và nhận diện âm thanh trên CPU.'
        : 'So sánh thử nghiệm với một người nói. Chưa đánh giá âm thanh.' + audio;
    const list = byId('measurements');
    list.replaceChildren();
    function add(name, text, outside = false) {
        const row = document.createElement('div');
        const dt = document.createElement('dt');
        const dd = document.createElement('dd');
        dt.textContent = name;
        dd.textContent = text;
        dd.classList.toggle('outside', outside);
        row.append(dt, dd);
        list.append(row);
    }
    if (items.closed_ms) {
        const [from, to] = items.closed_ms.relative_ms;
        const seconds = ms => (ms / 1000).toLocaleString('vi-VN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
        add('Đã thấy môi khép', seconds(from) + '–' + seconds(to) + ' giây');
    } else if (data.reasons.includes('closure_not_observed')) {
        add('Động tác khép môi', 'Chưa đo rõ');
    }
    const metrics = [
        ['mouth_width_ratio', 'Độ rộng miệng', 'Cần mở rộng khóe môi sang hai bên', 'Cần thu hẹp khóe môi lại nhẹ'],
        ['mouth_opening_ratio', 'Độ mở miệng', 'Cần hạ hàm mở miệng rộng hơn', 'Cần khép nhẹ miệng lại'],
        ['mouthPucker', 'Độ chúm môi', 'Cần chu và làm tròn môi hơn', 'Cần thả lỏng, giảm chúm môi'],
        ['closed_ms', 'Thời gian khép môi', 'Cần giữ môi khép lâu hơn', 'Cần bật mở môi sớm hơn'],
        ['release', 'Độ mở lại', 'Cần bật mở môi rõ hơn', 'Cần mở môi nhẹ nhàng hơn'],
    ];
    for (const [key, name, low, high] of metrics) {
        if (key === 'release' && data.target_ipa === 'm') continue;
        if (key === 'mouthPucker' && !items[key]) {
            add(name, 'Thiếu dữ liệu');
        } else if (items[key]) {
            const dir = items[key].direction;
            add(name, dir === 'within' ? 'Đạt chuẩn' : (dir === 'below' ? low : high),
                dir !== 'within');
        }
    }
    for (const [name, keys, okText, adjustText] of [
        ['Đường viền môi', ['outer_rms', 'inner_rms'], 'Phù hợp', 'Cần chỉnh dáng môi gọn hơn'],
        ['Chuyển động', ['dtw'], 'Ổn định', 'Cần giữ nhịp môi đều hơn'],
    ]) {
        const different = keys.some(k => items[k].direction === 'above');
        add(name, different ? adjustText : okText, different);
    }
    if (audioEval?.status === 'evaluated' && Array.isArray(audioEval.heard_phones)) {
        const heardText = audioEval.heard_phones.map(p => '/' + p + '/').join(' ') || 'Không rõ';
        add('Âm thanh nghe được', heardText, !audioEval.target_heard);
        if (audioEval.matched_mode === 'example_word' && audioEval.example_word && audioEval.word_score != null) {
            add('Từ ví dụ (' + audioEval.example_word + ')', audioEval.word_score + '%', audioEval.word_score < 75);
        }
    }
    if (Array.isArray(data.warnings) && data.warnings.includes('head_turned')) {
        add('Góc khuôn mặt', 'Hơi nghiêng (nên nhìn thẳng camera)', true);
    }
    const {tracked_frames: count, frame_count: total} = data.quality;
    add('Khung hình theo dõi được', count + '/' + total);
    byId('assessment').hidden = false;
    byId('assessment').focus();
}

byId('assess').onclick = async () => {
    if (!blob || !canAssess() || byId('assess').disabled) return;
    const current = generation;
    const controller = new AbortController();
    request = controller;
    const timeout = setTimeout(() => controller.abort(), 90000);
    const form = new FormData();
    form.append('ipa', target());
    const exampleWord = byId('example')?.textContent?.trim();
    if (exampleWord) form.append('example_word', exampleWord);
    if (saveDebug?.checked) form.append('save_debug', 'true');
    form.append('video', blob, blob.type.includes('mp4') ? 'clip.mp4' : 'clip.webm');
    preview.pause();
    byId('assessment').hidden = true;
    show('assessing', 'Đang phân tích khẩu hình và âm thanh…');
    try {
        const response = await fetch('/api/v1/evaluate-mouth', {
            method: 'POST', body: form, signal: controller.signal,
        });
        const data = await response.json();
        if (current !== generation) return;
        if (data.debug && saveDebug) {
            const messages = {
                saved: 'Đã lưu bản ghi ' + data.debug.id + ' trong .vva/mouth-debug/.',
                full: 'Đã đủ 100 bản ghi. Hãy dọn thư mục .vva/mouth-debug/ hoặc tải video về máy.',
                failed: 'Không lưu được bản ghi gỡ lỗi. Bạn vẫn có thể tải video về máy.',
            };
            byId('debug-status').textContent = messages[data.debug.status];
            saveDebug.checked = false;
        }
        if (!response.ok) {
            show('review', typeof data.detail === 'string' ? data.detail : 'Không xử lý được video. Hãy thử ghi lại.');
        } else if (data.status === 'compared') {
            show('review', 'Đã hoàn tất phân tích khẩu hình.');
            renderAssessment(data);
        } else {
            show('review', retryTips[data.reasons?.[0]] || 'Chưa đủ dữ liệu. Hãy ghi lại và giữ rõ vùng môi.');
        }
    } catch (error) {
        if (current === generation) {
            show('review', error.name === 'AbortError' ? 'Xử lý quá lâu. Hãy thử lại.'
                : 'Không nhận được kết quả. Kiểm tra kết nối rồi nhấn Đánh giá lại.');
        }
    } finally {
        clearTimeout(timeout);
        if (request === controller) request = null;
    }
};
window.addEventListener('pagehide', () => reset());

preview.addEventListener('error', () => {
    if (clip && preview.error) reset('Không thể phát bản ghi. Hãy kiểm tra camera và micro rồi ghi lại.');
});
