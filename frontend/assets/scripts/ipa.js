const container = document.querySelector('#ipa-sections'), search = document.querySelector('#sound-search'), empty = document.querySelector('#empty-state'); let filter = 'all';
function card([kind, symbol, label, example, instruction, mouth, speak]) {
    const hint = {round:'Môi tròn',open:'Mở hàm',th:'Lưỡi giữa răng',teeth:'Lưỡi gần lợi trên'};
    return `<article class="sound-card ${kind}">
        <div class="sound-head">
            <div>
                <div class="ipa-symbol">${symbol}</div>
                <span class="sound-label">${label}</span>
                <span class="example" lang="en">${example}</span>
            </div>
            <div class="sound-actions">
                <button class="speaker" type="button" data-speak="${speak}" aria-label="Nghe từ ${example}" title="Nghe từ ${example}">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9h4l5-5v16l-5-5H3zM16 8q4 4 0 8M19 5q7 7 0 14"/></svg>
                </button>
                <button type="button" data-face="${symbol}" aria-label="Xem khẩu hình ${symbol}" title="Xem khẩu hình ${symbol}" aria-haspopup="dialog" aria-controls="face-dialog">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12Q12 -2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>
                </button>
            </div>
        </div>
        <div class="mouth-row"><div class="mouth ${mouth}" aria-hidden="true"></div>
            <div class="mouth-info"><strong>Khẩu hình miệng</strong>${hint[mouth] || 'Môi thả lỏng'}</div>
        </div>
        <p class="instruction"><i class="fa-solid fa-arrow-right" aria-hidden="true"></i>${instruction}</p>
    </article>`;
}

const dialog = document.querySelector('#face-dialog');
const frame = document.querySelector('#face-frame');
const statusText = document.querySelector('#face-status');
let currentSymbol;

function showFace() {
    const player = frame.contentWindow.facePlayer;
    if (!player) {
        statusText.textContent = 'Không tải được mẫu phát âm. Hãy đóng và thử lại.';
        return;
    }
    statusText.hidden = true;
    player.play(currentSymbol);
    frame.contentWindow.scrollTo(0,0);
}

frame.addEventListener('load', () => {
    if (!frame.hasAttribute('src')) return;
    const model = frame.contentDocument.querySelector('.model');
    if (model) {
        frame.contentDocument.addEventListener('keydown', event => {
            if (event.key === 'Escape') {
                event.preventDefault();
                dialog.close();
            }
        });
        new ResizeObserver(() => {
            if (dialog.open) frame.height = Math.ceil(model.getBoundingClientRect().height);
        }).observe(model);
    }
    if (dialog.open) showFace();
});
container.addEventListener('click', event => {
    const button = event.target.closest('[data-face]');
    if (!button) return;
    window.speechSynthesis?.cancel();
    currentSymbol = button.dataset.face;
    document.querySelector('#face-title').textContent = 'Khẩu hình '+currentSymbol;
    dialog.showModal();
    if (frame.contentWindow.facePlayer) showFace();
    else {
        statusText.hidden = false;
        statusText.textContent = 'Đang tải khẩu hình…';
        frame.src = '/ipa-face/face.html?embedded';
    }
});
document.querySelector('#close-face').onclick = () => dialog.close();
dialog.addEventListener('close', () => {
    if (!dialog.open) frame.contentWindow.facePlayer?.stop();
});
function render(){ const query = search.value.trim().toLowerCase(); const shown = sounds.filter(s => (filter === 'all' || s[0] === filter) && [s[1],s[2],s[3],s[4],s[0] === 'vowel' ? 'nguyên âm' : 'phụ âm'].join(' ').toLowerCase().includes(query)); container.innerHTML = ['vowel','consonant'].map(kind => { const group=shown.filter(s=>s[0]===kind); if(!group.length)return ''; const title=kind==='vowel'?'20 nguyên âm':'24 phụ âm'; const note=kind==='vowel'?'12 đơn âm · 8 nguyên âm đôi':'Hữu thanh và vô thanh'; return `<section class="sound-section"><div class="section-heading"><h2>${title}</h2><p>${note}</p></div><div class="sound-grid">${group.map(card).join('')}</div></section>`}).join(''); empty.hidden=shown.length>0; }
document.querySelectorAll('.filter').forEach(button => button.addEventListener('click',()=>{filter=button.dataset.filter;document.querySelectorAll('.filter').forEach(b=>b.classList.toggle('active',b===button));render()})); search.addEventListener('input',render);
document.addEventListener('click', event => { const button=event.target.closest('[data-speak]'); if(!button)return; speechSynthesis.cancel(); const utterance=new SpeechSynthesisUtterance(button.dataset.speak); utterance.lang='en-GB'; utterance.rate=.72; button.classList.add('playing'); utterance.onend=utterance.onerror=()=>button.classList.remove('playing'); speechSynthesis.speak(utterance); });
const topButton=document.querySelector('#scroll-top'); window.addEventListener('scroll',()=>topButton.classList.toggle('show',scrollY>360)); topButton.addEventListener('click',()=>scrollTo({top:0,behavior:'smooth'})); render();
