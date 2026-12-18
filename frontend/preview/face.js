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
  el('head').setAttribute('d', `M72 165Q65 50 180 56Q295 50 288 165L280 233
    Q277 ${jaw-48} 217 ${jaw-9}Q180 ${jaw+10} 143 ${jaw-9}Q83 ${jaw-48} 80 233Z`);
  const top = -h*.32;
  const base = h+top;
  const edge = w>40 ? -3 : 1;
  const left = `M${-w} ${edge}`;
  const right = `${w} ${edge}`;
  const arch = `${left} C${-w*.68} ${top*1.33} ${w*.68} ${top*1.33} ${right}`;
  const bowl = `C${w*.72} ${base*1.33} ${-w*.72} ${base*1.33} ${-w} ${edge}`;
  const lip = w<30 ? 14 : 10;
  el('upper').setAttribute('d', `${arch} Q${w*.38} ${top-lip-4} 0 ${top-lip+2} Q${-w*.38} ${top-lip-4} ${-w} ${edge}`);
  el('lower').setAttribute('d', `${left} C${-w*.63} ${(base+lip+2)*1.33} ${w*.63} ${(base+lip+2)*1.33} ${right} ${bowl}`);
  el('gap').setAttribute('d', h ? arch+bowl : left+'Q0 2 '+right);
  el('shadow').setAttribute('cy',base+lip+9);
  el('tongue').setAttribute('cy',base+(w<30 || h<18 ? 17 : 5));
  const line = top+t;
  el('teeth').setAttribute('d', `M-45 -30H45V${line-5}Q0 ${line+5} -45 ${line-5}Z`);
  el('seams').setAttribute('d', [-32,-18,0,18,32].map(x =>
    `M${x} -20V${line-5*x*x/2025}`).join(''));
  el('bottom').setAttribute('d', h>10 && t>=6 && kind!=='dental'
    ? `M-39 ${base-1}Q0 ${base-8} 39 ${base-1}V40H-39Z` : '');
  el('tip').style.display = ['dental','raised'].includes(kind) ? '' : 'none';
  el('tip').setAttribute('transform',kind==='raised' ? 'translate(0 -5)' : 'translate(0 1)');
}

let frame;
function selectSound(button, [,symbol,,word,guide]) {
  cancelAnimationFrame(frame);
  document.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed','false');
  button.setAttribute('aria-pressed','true');
  el('symbol').textContent = symbol;
  el('word').textContent = word;
  el('guide').textContent = guide;
  el('pose').textContent = 'Khẩu hình nam ' + symbol;
  const key = symbol.slice(1,-1);
  if (poses[key]) return draw(poses[key]);
  const [from,to] = [...key].map(letter => poses[letter]);
  draw(from);
  const start = performance.now();
  function step(now) {
    const progress = Math.min(1, Math.max(0,(now-start-450)/950));
    const mix = matchMedia('(prefers-reduced-motion: reduce)').matches
      ? Math.round(progress) : progress*progress*(3-2*progress);
    draw(from.map((value,i) => value+(to[i]-value)*mix));
    if (progress<1) frame = requestAnimationFrame(step);
  }
  frame = requestAnimationFrame(step);
}

const groups = document.querySelectorAll('fieldset div');
sounds.forEach((sound,index) => {
  const button = document.createElement('button');
  button.textContent = sound[1];
  button.setAttribute('aria-pressed','false');
  button.onclick = () => selectSound(button,sound);
  groups[sound[0]==='consonant' ? 2 : poses[sound[1].slice(1,-1)] ? 0 : 1].append(button);
  if (!index) button.click();
});
