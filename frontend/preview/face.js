// Half-width, opening, visible upper teeth and optional articulation.
const poses = {
  'iː':[48,11,7], ɪ:[40,14,7], e:[43,21,8], æ:[47,33,9],
  ʌ:[34,26,6], 'ɑː':[39,39,7], ɒ:[26,30,3], 'ɔː':[21,24,1],
  ʊ:[22,16,1], 'uː':[15,13,0], 'ɜː':[34,17,6], ə:[33,12,4],
  a:[40,35,7], ɔ:[22,26,2],
};
for (const [letters, pose] of [
  ['p b m',[37,0,0]], ['t d n',[36,12,8]], ['k g ŋ h',[36,21,6]],
  ['f v',[37,9,10,'bite']], ['θ ð',[39,18,8,'dental']],
  ['s z',[43,12,7]], ['ʃ ʒ tʃ dʒ',[26,12,7]],
  ['l',[38,20,8,'raised']], ['r',[25,16,4]], ['j',[42,12,7]], ['w',[14,12,0]]
]) {
  for (const letter of letters.split(' ')) poses[letter] = pose;
}

const el = id => document.getElementById(id);
function draw([w,h,t,kind]) {
  const jaw = 326 + h * .55;
  el('chin').setAttribute('d', `M83 243Q100 ${jaw-32} 146 ${jaw-16}Q180 ${jaw-6} 214 ${jaw-16}Q260 ${jaw-32} 277 243Q268 ${jaw-39} 216 ${jaw-9}Q180 ${jaw+10} 144 ${jaw-9}Q92 ${jaw-39} 83 243`);
  el('head').setAttribute('d', `M72 165Q65 50 180 56Q295 50 288 165L280 233
    Q277 ${jaw-48} 217 ${jaw-9}Q180 ${jaw+10} 143 ${jaw-9}Q83 ${jaw-48} 80 233Z`);
  const top = -h*.32;
  const base = h+top;
  const edge = 1 - Math.max(0,w-40)*.5;
  const left = `M${-w} ${edge}`;
  const right = `${w} ${edge}`;
  const arch = `${left} C${-w*.68} ${top*1.33} ${w*.68} ${top*1.33} ${right}`;
  const bowl = `C${w*.72} ${base*1.33} ${-w*.72} ${base*1.33} ${-w} ${edge}`;
  const lip = 10 + Math.min(4, Math.max(0,(34-w)/3));
  el('upper').setAttribute('d', `${arch} Q${w*.38} ${top-lip-4} 0 ${top-lip+2} Q${-w*.38} ${top-lip-4} ${-w} ${edge}`);
  el('lower').setAttribute('d', `${left} C${-w*.63} ${(base+lip+2)*1.33} ${w*.63} ${(base+lip+2)*1.33} ${right} ${bowl}`);
  el('gap').setAttribute('d', h ? arch+bowl : left+'Q0 2 '+right);
  el('shadow').setAttribute('cy',base+lip+9);
  el('shine').setAttribute('d',`M${-w*.29} ${base+5}q${w*.2} 2 ${w*.38} 1`);
  el('tongue').setAttribute('cy',base+(w<30 || h<18 ? 17 : 5));
  const line = top+t;
  const bite = kind==='bite';
  const toothEdge = x => line-5*x*x/2025;
  const joints = [45,32,18,0,-18,-32,-45];
  let teeth = `M-45 -30H45V${toothEdge(45)-1}`;
  for (let i=1; i<joints.length; i++) {
    const x = joints[i], prev = joints[i-1];
    teeth += ` C${prev-1} ${toothEdge(prev)+1} ${x+1} ${toothEdge(x)+1} ${x} ${toothEdge(x)-1}`;
  }
  el('teeth').setAttribute('d',teeth+'Z');
  el('seams').setAttribute('d', [-32,-18,0,18,32].map(x =>
    `M${x} -20V${line-5*x*x/2025}`).join(''));
  el('bottom').setAttribute('d', h>10 && t>=6 && !bite && kind!=='dental'
    ? `M-39 ${base-1}Q0 ${base-8} 39 ${base-1}V40H-39Z` : '');
  el('tip').style.display = ['dental','raised'].includes(kind) ? '' : 'none';
  el('tip').setAttribute('transform',kind==='raised' ? 'translate(0 -5)' : 'translate(0 1)');
}

// eSpeak NG English male voice. Each WAV includes 400 ms for preparation
// and 400 ms for release. Keep IDs independent of the picker order.
const clips = 'iː ɪ e æ ʌ ɑː ɒ ɔː ʊ uː ɜː ə eɪ aɪ ɔɪ aʊ əʊ ɪə eə ʊə p b t d k g f v θ ð s z ʃ ʒ tʃ dʒ m n ŋ h l r j w'.split(' ');
const rest = [34,0,0];
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
let frame, audio, selected;

function sequence(key,end) {
  const [first,last] = poses[key] ? [poses[key]] : [...key].map(letter => poses[letter]);
  const stages = [[0,rest,'Chuẩn bị']];
  if (['p','b','t','d','k','g'].includes(key)) {
    stages.push([.14,poses.ə,'Chuẩn bị'], [.29,first,'Giữ hơi'],
      [.39,first,'Giữ hơi'], [.49,[36,19,6],'Bật hơi']);
  } else if (['tʃ','dʒ'].includes(key)) {
    stages.push([.25,poses.t,'Chuẩn bị'], [.38,poses.t,'Giữ hơi'], [.45,first,'Nhả hơi']);
  } else {
    if (key==='m') stages.push([.14,poses.ə,'Chuẩn bị']);
    stages.push([.34,first,'Vào âm'], [.4,first,'Phát âm']);
    if (last) stages.push([end-.04,last,'Chuyển âm']);
    if (['j','w'].includes(key)) stages.push([end,[34,16,4],'Lướt âm']);
  }
  stages.push([end+.08,stages.at(-1)[1],'Thả lỏng'],[end+.4,rest,'Sẵn sàng']);
  return stages;
}

function renderAt(stages,time) {
  const next = stages.findIndex(([at]) => at>time);
  if (next<1) {
    el('phase').textContent = 'Sẵn sàng';
    articulation.render(selected,0,1,0,34,reduced.matches);
    return draw(rest);
  }
  const [start,a,label] = stages[next-1];
  const [end,b] = stages[next];
  const p = (time-start)/(end-start);
  const mix = reduced.matches ? Math.round(p) : p*p*(3-2*p);
  const pose = a.slice(0,3).map((v,i) => v+(b[i]-v)*mix);
  draw([...pose,mix<.5 ? a[3] : b[3]]);
  articulation.render(selected,time,audio.duration-.4,pose[1],pose[0],reduced.matches);
  if (el('phase').textContent!==label) el('phase').textContent = label;
}

const timeline = el('timeline');
const clock = seconds => seconds.toFixed(2).replace('.',',')+' s';
let stages;

function updateView(time) {
  timeline.value = Math.round(time*1000);
  timeline.setAttribute('aria-valuetext',clock(time));
  el('time').textContent = clock(time)+' / '+clock(audio.duration);
  renderAt(stages,time);
}

function refresh() {
  if (!audio.paused && stages) {
    updateView(audio.currentTime);
    frame = requestAnimationFrame(refresh);
  }
}

function errorState() {
  cancelAnimationFrame(frame);
  el('error').textContent = 'Không phát được âm. Chọn lại âm để thử lại.';
  el('play').textContent = 'Thử lại';
}

function resume() {
  const clip = audio;
  el('error').textContent = '';
  clip.play().catch(error => {
    if (clip===audio && error.name!=='AbortError') errorState();
  });
}

function loadSound(autoplay) {
  cancelAnimationFrame(frame);
  audio?.pause();
  draw(rest);
  articulation.describe(selected);
  articulation.render(selected,0,1,0,34,reduced.matches);
  el('inspect').disabled = true;
  stages = null;
  timeline.value = 0;
  timeline.disabled = true;
  el('time').textContent = '';
  el('error').textContent = '';
  el('phase').textContent = 'Đang tải…';
  el('play').textContent = 'Phát';
  const id = String(clips.indexOf(selected)).padStart(2,'0');
  const clip = new Audio('audio/'+id+'.wav');
  audio = clip;
  clip.loop = el('loop').getAttribute('aria-pressed')==='true';
  clip.playbackRate = Number(el('speed').value);
  clip.onloadedmetadata = () => {
    if (clip!==audio) return;
    stages = sequence(selected,clip.duration-.4);
    timeline.max = Math.round(clip.duration*1000);
    timeline.disabled = false;
    el('inspect').disabled = false;
    updateView(0);
    if (!autoplay) el('phase').textContent = 'Sẵn sàng';
  };
  clip.onplay = () => {
    if (clip===audio) el('play').textContent = 'Tạm dừng';
  };
  clip.onplaying = () => {
    if (clip!==audio) return;
    cancelAnimationFrame(frame);
    refresh();
  };
  clip.onpause = () => {
    if (clip!==audio || !clip.paused) return;
    cancelAnimationFrame(frame);
    el('play').textContent = clip.ended ? 'Phát lại' : 'Tiếp tục';
  };
  clip.onended = () => {
    if (clip!==audio) return;
    updateView(clip.duration);
    el('play').textContent = 'Phát lại';
  };
  clip.onerror = () => {
    if (clip!==audio) return;
    el('phase').textContent = 'Lỗi âm thanh';
    errorState();
  };
  if (autoplay) resume();
}

el('play').onclick = () => {
  if (audio.error) loadSound(true);
  else if (audio.paused) resume();
  else audio.pause();
};
el('replay').onclick = () => {
  if (audio.error) return loadSound(true);
  audio.currentTime = 0;
  resume();
};
el('loop').onclick = () => {
  audio.loop = !audio.loop;
  el('loop').setAttribute('aria-pressed',String(audio.loop));
  if (audio.loop && audio.paused) resume();
};
el('speed').onchange = () => { audio.playbackRate = Number(el('speed').value); };
el('inspect').onclick = () => {
  timeline.value = Math.round(articulation.at(selected,audio.duration-.4)*1000);
  timeline.oninput();
};
timeline.oninput = () => {
  audio.pause();
  const time = timeline.value===timeline.max ? audio.duration : Number(timeline.value)/1000;
  audio.currentTime = time;
  updateView(time);
};

function selectSound(button, [,symbol,,word,guide]) {
  document.querySelector('fieldset [aria-pressed=true]')?.setAttribute('aria-pressed','false');
  button?.setAttribute('aria-pressed','true');
  el('symbol').textContent = symbol;
  el('word').textContent = word;
  el('guide').textContent = guide;
  el('pose').textContent = 'Khẩu hình nam ' + symbol;
  selected = symbol.slice(1,-1);
}

if (new URLSearchParams(location.search).has('embedded')) {
  document.body.classList.add('embedded');
  window.facePlayer = {
    play(symbol) {
      const sound = sounds.find(item => item[1]===symbol);
      selectSound(null,sound);
      el('loop').setAttribute('aria-pressed','false');
      loadSound(true);
    },
    stop() {
      audio?.pause();
      cancelAnimationFrame(frame);
    }
  };
} else {
  const groups = document.querySelectorAll('fieldset div');
  sounds.forEach((sound,index) => {
    const button = document.createElement('button');
    button.textContent = sound[1];
    button.setAttribute('aria-pressed','false');
    button.onclick = () => {
      selectSound(button,sound);
      loadSound(true);
      const views = document.querySelector('.views');
      if (views.getBoundingClientRect().top < 0) views.scrollIntoView({block:'start'});
    };
    groups[sound[0]==='consonant' ? 2 : poses[sound[1].slice(1,-1)] ? 0 : 1].append(button);
    if (!index) {
      selectSound(button,sound);
      loadSound(false);
    }
  });
}
