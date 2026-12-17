const byId = id => document.getElementById(id);
const preview = byId('preview');
const notice = byId('notice');
const groups = document.querySelectorAll('.phonemes');
const initialMessage = notice.textContent;
let stream, recording, clip, interval;
let generation = 0;

function show(state, message) {
    const busy = ['loading', 'recording', 'saving'].includes(state);
    byId('standby').hidden = !['idle', 'loading'].includes(state);
    byId('camera').disabled = busy;
    byId('live').hidden = !['ready', 'recording'].includes(state);
    byId('off').hidden = busy;
    byId('timer').classList.toggle('recording', state === 'recording');
    byId('timer').textContent = busy ? 'Đang ghi 00:00' : 'Xem trước';
    byId('start').disabled = busy;
    byId('start').querySelector('span').textContent = clip ? 'Ghi lại' : 'Bắt đầu ghi';
    byId('stop').disabled = state !== 'recording';
    byId('assess').disabled = state !== 'review';
    document.querySelectorAll('.picker fieldset').forEach(group => group.disabled = busy);
    notice.textContent = message;
}

function releaseCamera() {
    clearInterval(interval);
    stream?.getTracks().forEach(track => track.stop());
    stream = null;
    preview.srcObject = null;
}

function clearClip() {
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
                video: { facingMode: 'user' }, audio: true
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
            clip = URL.createObjectURL(new Blob(chunks, { type: chunks[0].type }));
            preview.src = clip;
            preview.muted = false;
            preview.controls = true;
            show('review', 'Bạn có thể xem lại video. Ghi lại hoặc đổi âm sẽ xóa bản ghi này.');
        };
        recorder.start();
        show('recording', 'Phát âm trước camera rồi nhấn Kết thúc.');
        const began = Date.now();
        interval = setInterval(() => {
            const seconds = Math.floor((Date.now() - began) / 1000);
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
    button.title = example;
    button.setAttribute('aria-pressed', 'false');
    button.addEventListener('click', () => {
        if (button.getAttribute('aria-pressed') === 'true') return;
        if (clip) reset();
        document.querySelector('.picker [aria-pressed=true]')?.setAttribute('aria-pressed', 'false');
        button.setAttribute('aria-pressed', 'true');
        byId('symbol').textContent = symbol;
        byId('example').textContent = example;
        byId('tip').textContent = tip;
    });
    groups[kind === 'consonant' ? 2 : index < 12 ? 0 : 1].append(button);
    if (!index) button.click();
});

byId('camera').onclick = () => start(false);
byId('off').onclick = () => reset();
byId('start').onclick = () => start(true);
byId('stop').onclick = stop;
byId('assess').onclick = () => {
    notice.textContent = 'Tính năng chấm khẩu hình đang được phát triển. Bạn có thể xem lại video và đối chiếu với hướng dẫn của âm đã chọn.';
};
window.addEventListener('pagehide', () => reset());

preview.addEventListener('error', () => {
    if (clip && preview.error) reset('Không thể phát bản ghi. Hãy kiểm tra camera và micro rồi ghi lại.');
});
