// Sagittal teaching diagram. Coordinates describe the tip and highest part
// of the tongue. Timings follow the padded clips in face.js, not a live sensor.
const articulation = (() => {
  const neutral = [107,166,167,147];
  const targets = {};
  function add(keys,shape,note,contact) {
    for (const key of keys.split(' ')) targets[key] = {shape,note,contact};
  }
  add('iː',[102,166,137,120],'Nâng cao phần trước lưỡi, giữ môi kéo ngang.');
  add('ɪ',[104,166,146,129],'Nâng phần trước lưỡi, thấp hơn một chút so với /iː/.');
  add('e',[103,175,144,141],'Nâng vừa phần trước lưỡi.');
  add('æ',[100,185,143,161],'Hạ hàm, giữ lưỡi thấp và hướng về trước.');
  add('a',[102,184,154,165],'Bắt đầu với lưỡi thấp.');
  add('ʌ',[106,179,173,155],'Hạ phần giữa lưỡi, môi thả lỏng.');
  add('ɑː',[114,188,196,164],'Hạ hàm và đưa lưỡi thấp về sau.');
  add('ɒ',[112,182,199,156],'Hạ phần sau lưỡi, môi hơi tròn.');
  add('ɔː ɔ',[110,175,203,139],'Nâng vừa phần sau lưỡi và làm tròn môi.');
  add('ʊ',[108,171,190,131],'Nâng phần sau lưỡi, môi hơi tròn.');
  add('uː',[106,169,192,121],'Nâng cao thân lưỡi và chúm môi.');
  add('ɜː',[108,171,168,141],'Giữ phần giữa lưỡi ở độ cao vừa.');
  add('ə',neutral,'Thả lỏng lưỡi ở giữa khoang miệng.');
  add('p b',neutral,'Khép hai môi để giữ hơi rồi mở nhanh.',[59,160]);
  add('m',neutral,'Khép hai môi và để hơi thoát qua mũi.',[59,160]);
  add('t d n',[103,132,157,150],'Đặt đầu lưỡi lên lợi ngay sau răng trên.',[103,132]);
  add('k g ŋ',[107,168,215,119],'Nâng phần sau lưỡi chạm vòm mềm.',[215,119]);
  add('f v',neutral,'Đưa môi dưới chạm nhẹ răng cửa trên.',[83,153]);
  add('θ ð',[65,157,147,148],'Đưa đầu lưỡi ra giữa hai hàm răng.',[83,154]);
  add('s z',[105,142,143,139],'Tạo khe hẹp gần lợi trên cho hơi đi qua.');
  add('ʃ ʒ tʃ dʒ',[113,143,136,126],'Nâng mặt lưỡi về phía sau lợi trên, môi hơi tròn.');
  add('h',neutral,'Giữ khoang miệng mở, để hơi đi qua thanh môn.');
  add('l',[103,132,166,156],'Đầu lưỡi chạm lợi trên, hơi đi dọc hai bên lưỡi.',[103,132]);
  add('r',[127,133,176,150],'Hướng đầu lưỡi lên sau lợi nhưng không chạm vòm.');
  add('j',[101,165,148,119],'Nâng phần trước lưỡi sát vòm cứng rồi hạ xuống.');
  add('w',[107,166,205,125],'Nâng phần sau lưỡi, chúm môi rồi mở ra.');
  const slides = {
    eɪ:'Từ /e/ nâng lưỡi về /ɪ/.', aɪ:'Từ vị trí thấp, nâng lưỡi về /ɪ/.',
    ɔɪ:'Chuyển lưỡi từ sau ra trước, môi bớt tròn.', aʊ:'Nâng lưỡi về sau và tròn môi dần.',
    əʊ:'Từ giữa miệng, nâng lưỡi về sau và tròn môi.', ɪə:'Hạ phần trước lưỡi về giữa miệng.',
    eə:'Đưa phần trước lưỡi về vị trí trung tâm.', ʊə:'Đưa phần sau lưỡi về giữa, thả lỏng môi.'
  };
  const node = id => document.getElementById(id);
  const path = (id,d) => node(id).setAttribute('d',d);
  const blend = (a,b,p) => a.map((v,i) => v+(b[i]-v)*p);
  const stop = key => ['p','b','t','d','k','g','tʃ','dʒ'].includes(key);
  const nasal = key => ['m','n','ŋ'].includes(key);
  const voiced = key => !['p','t','k','f','θ','s','ʃ','tʃ','h'].includes(key);
  const at = (key,end) => stop(key) ? .35 : slides[key] ? .4+(end-.4)*.55 : .4+(end-.4)*.4;

  function describe(key) {
    const note = slides[key] || targets[key].note;
    const route = nasal(key) ? 'Hơi qua mũi' : key==='l' ? 'Hơi qua hai bên' : 'Hơi qua miệng';
    const voice = voiced(key) ? 'Có rung dây thanh' : 'Không rung dây thanh';
    node('route').textContent = route;
    node('voice').textContent = voice;
    node('voice').classList.toggle('voiced',voiced(key));
    node('placement').textContent = note;
    node('section-desc').textContent = [key,note,route,voice].join(' ');
  }

  function render(key,time,end,opening,width,simple) {
    function ramp(start,finish) {
      const p = Math.min(1,Math.max(0,(time-start)/(finish-start)));
      return simple ? Math.round(p) : p*p*(3-2*p);
    }
    const hold = ramp(0,.29)*(1-ramp(end+.08,end+.4));
    const release = ramp(.39,.49);
    const closure = stop(key) && time<.4;
    const sounding = time>=.4 && time<end;
    const target = targets[key] || targets[key[0]];
    let shape = target.shape;
    if (slides[key]) shape = blend(shape,targets[key[1]].shape,ramp(.4,end-.04));
    if (key==='tʃ' || key==='dʒ') shape = blend([118,123,150,140],shape,release);
    else if (stop(key)) shape = blend(shape,neutral,release);
    if (key==='w' || key==='j') shape = blend(shape,neutral,ramp(.4,end));
    const [x,y,u,v] = blend(neutral,shape,hold);
    const jaw = opening*.72;
    const lip = 52-Math.max(0,34-width)*.55;
    const bite = ['f','v'].includes(key) ? hold : 0;
    const port = nasal(key) ? hold : 0;
    const rear = 271-34*port;
    path('velum',`M207 106Q240 100 ${rear} ${101+port*30}L${rear} ${111+port*36}Q231 114 211 121Z`);
    path('upper-profile',`M81 135Q${lip-18} 141 ${lip} 160L79 156Z`);
    node('mandible').setAttribute('transform',`translate(0 ${jaw})`);
    path('lower-profile',`M${lip} 160Q${64+18*bite} ${160-24*bite} ${80+4*bite} ${162-16*bite}L91 188Q${lip-11} 180 ${lip} 160Z`);
    path('muscle',`M226 249Q217 210 143 ${197+jaw*.5}Q${x-8} ${y+15} ${x} ${y}C${x+9} ${y-4} ${u-22} ${v} ${u} ${v}C${u+30} ${v} 235 173 233 221Z`);
    const point = (key==='tʃ'||key==='dʒ') ? [118,123] : target.contact;
    const mark = node('contact');
    mark.style.display = point && hold>.97 && (!stop(key)||closure) ? '' : 'none';
    if (point) {
      mark.setAttribute('cx',point[0]);
      mark.setAttribute('cy',point[1]);
    }
    const vibration = voiced(key) && sounding;
    const gap = vibration ? 3+(simple ? 0 : Math.sin(time*65)*2) : 9;
    path('folds',`M221 260L${249-gap} 269L221 277ZM283 260L${249+gap} 269L283 277Z`);
    node('folds').setAttribute('fill',vibration ? '#047857' : '#8b493f');
    const air = node('air');
    air.style.display = sounding ? '' : 'none';
    air.setAttribute('stroke-dashoffset',simple ? 0 : -time*125);
    const middle = Math.max(117,v-9);
    const outlet = 160+jaw*.38;
    const stream = nasal(key)
      ? 'Q259 72 228 66Q144 33 72 91L27 106'
      : `Q257 ${middle} ${u} ${middle}Q125 115 98 156Q80 ${outlet} 23 ${outlet}`;
    path('air','M249 291L249 173'+stream);
  }
  return {describe,render,at};
})();
