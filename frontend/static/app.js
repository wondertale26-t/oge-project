let TASKS = [], KES = null, CAUSES = [], CURRENT = null;

const jget = async u => { const r = await fetch(u); if (!r.ok) throw new Error(u + ' → ' + r.status); return r.json(); };

let SEC_NAMES = {1:'Числа и вычисления',2:'Алгебраические выражения',3:'Уравнения и неравенства',4:'Числовые последовательности',5:'Функции',6:'Координаты',7:'Геометрия',8:'Вероятность и статистика'};
const fmtT = s => s == null ? '—' : Math.floor(s/60) + ':' + String(s%60).padStart(2,'0');
const EMPTY_RIGHT = '<div class="empty-state"><div class="empty-icon">👈</div><p>Откройте раздел и выберите тему</p></div>';

/* ---------- картинки с запасными путями ---------- */
function imgCandidates(rel) {
  const clean = String(rel || '').replace(/\\/g, '/').replace(/^\/+/, '');
  const cands = [];
  if (clean.startsWith('/files/')) {
    const inner = clean.slice('/files/'.length);
    cands.push('/files/' + inner, '/files/data/' + inner, inner);
  } else {
    cands.push('/files/' + clean, '/files/data/' + clean, '/data/' + clean, clean);
  }
  return [...new Set(cands)];
}
function imgTag(rel) {
  const cands = imgCandidates(rel);
  const data = cands.map(c => c.replace(/"/g, '&quot;')).join('|');
  return `<img src="${cands[0]}" data-cands="${data}" data-ci="0" loading="lazy" alt="Иллюстрация"
    onerror="(function(i){var a=i.dataset.cands.split('|');var n=+i.dataset.ci+1;if(n<a.length){i.dataset.ci=n;i.src=a[n];}else{i.style.display='none';}})(this)">`;
}

/* ---------- сплиттер ---------- */
function setupSplitter() {
  const sp = document.getElementById('splitter'), sb = document.getElementById('sidebar');
  if (!sp || !sb) return;
  let dragging = false, startX = 0, startW = 0;
  sp.addEventListener('mousedown', e => { dragging = true; startX = e.clientX; startW = sb.offsetWidth; sp.classList.add('active'); document.body.style.userSelect = 'none'; });
  document.addEventListener('mousemove', e => { if (!dragging) return; sb.style.width = Math.max(200, Math.min(600, startW + (e.clientX - startX))) + 'px'; });
  document.addEventListener('mouseup', () => { dragging = false; sp.classList.remove('active'); document.body.style.userSelect = ''; });
}

/* ---------- дерево тем банка ---------- */
function renderTree() {
  const box = document.getElementById('tree-container'); if (!box) return; box.innerHTML = '';
  Object.keys(KES.sections).sort((a, b) => +a - +b).forEach(sec => {
    const subs = Object.keys(KES.subsections).filter(k => k.startsWith(sec + '.') &&
      (!KES.subsections[k].unmapped || KES.subsections[k].tasks));
    const total = TASKS.filter(t=>(t.zones||[t.zone]).some(z=>String(z).startsWith(sec+'.'))).length;
    if(sec.startsWith('И')!==($('subject').value==='inf'))return;
    const el = document.createElement('div'); el.className = 'tree-section collapsed';
    el.innerHTML = `<div class="tree-header"><span class="toggle-icon">▶</span><span class="section-code">${sec}</span>
      <span class="section-name">${KES.sections[sec]}</span><span class="task-count">${total}</span></div><div class="subsections"></div>`;
    const sub = el.querySelector('.subsections');
    subs.forEach(k => {
      const it = document.createElement('div'); it.className = 'tree-item';
      const meta=KES.subsections[k];
      it.dataset.zone=k;
      it.innerHTML = `<span class="section-name">${esc(meta.unmapped?meta.name:k+' '+meta.name)}</span><span class="task-count">${meta.tasks || 0}</span>`;
      it.onclick = () => selectZone(k, it);
      it.tabIndex=0;
      it.setAttribute('role','button');
      it.onkeydown=e=>{ if(e.key==='Enter'||e.key===' '){e.preventDefault();it.click();} };
      sub.appendChild(it);
    });
    const heading=el.querySelector('.tree-header');
    heading.setAttribute('role','button');
    heading.tabIndex=0;
    heading.setAttribute('aria-expanded','false');
    heading.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();heading.click();}};
    heading.onclick = () => {
      heading.setAttribute('aria-expanded',String(el.classList.contains('collapsed')));
      el.classList.toggle('collapsed');
      el.querySelector('.toggle-icon').textContent = el.classList.contains('collapsed') ? '▶' : '▼';
    };
    box.appendChild(el);
  });
}
function collapseAllSections() {
  document.querySelectorAll('.tree-section').forEach(s => { s.classList.add('collapsed'); s.querySelector('.tree-header').setAttribute('aria-expanded','false'); const i = s.querySelector('.toggle-icon'); if (i) i.textContent = '▶'; });
}
function toggleCatalog(open) {
  const button = document.getElementById('toggle-catalog');
  if (!button) return;
  if (open === undefined) open = button.getAttribute('aria-expanded') !== 'true';
  button.setAttribute('aria-expanded', String(open));
  button.textContent = open ? 'Скрыть темы' : 'Выбрать тему';
}
function resetContent() {
  toggleCatalog(true);
  document.querySelectorAll('.tree-item').forEach(i => i.classList.remove('selected'));
  const ct = document.getElementById('current-title'); if (ct) ct.textContent = 'Выберите тему';
  const zs = document.getElementById('zone-stats'); if (zs) zs.textContent = '';
  const tl = document.getElementById('tasks-list'); if (tl) tl.innerHTML = EMPTY_RIGHT;
}
function selectZone(code, el) {
  const fromTree=el?.contains(document.activeElement);
  toggleCatalog(false);
  document.getElementById('tasks-list').scrollTop=0;
  document.querySelectorAll('.tree-item').forEach(i => i.classList.remove('selected'));
  if (el) el.classList.add('selected');
  const meta = KES.subsections[code];
  const ct = document.getElementById('current-title'); if (ct) ct.textContent = meta.unmapped ? meta.name : `${code}. ${meta.name}`;
  const zs = document.getElementById('zone-stats'); if (zs) zs.textContent = `Задач в теме: ${meta.tasks || 0} · классы: ${meta.grades}`;
  renderTasks(TASKS.filter(t => (t.zones || [t.zone]).includes(code)));
  if(fromTree&&matchMedia('(max-width:760px)').matches)ct?.focus({preventScroll:true});
}

/* ---------- задачи ---------- */
function renderTasks(list) {
  const box = document.getElementById('tasks-list'); if (!box) return;
  if (!list.length) { box.innerHTML = '<div class="empty-state"><p>В этой теме задач пока нет</p></div>'; return; }
  box.innerHTML = '';
  list.forEach(t => {
    const card = document.createElement('div'); card.className = 'task-card'; card.id = 'card-' + t.qid;
    card.dataset.t0 = Date.now();
    let bodyHtml;
    if (t.html_display) bodyHtml = `<div class="task-text task-html">${t.html_display}</div>`;
    else {
      const imgs = (t.local_images_url || []).map(imgTag).join('');
      bodyHtml = `<div class="task-text">${esc(t.text || '')}</div>` + (imgs ? `<div class="task-images">${imgs}</div>` : '');
    }
    const optionRows=(t.options||[]);
    const fragment=document.createElement('template');fragment.innerHTML=bodyHtml;
    const embedded=fragment.content.querySelectorAll('.oge-answer-options > li');
    const hasEmbedded=embedded.length>0&&embedded.length===optionRows.length;
    const opts = !hasEmbedded ? optionRows.map(o =>
      `<label class="option"><input type="radio" name="opt-${t.qid}" value="${esc(o.text)}"> ${esc(o.text)}</label>`).join('') : '';
    if (hasEmbedded){
      embedded.forEach((item,i)=>{
        const label=document.createElement('label');label.className='option';
        const radio=document.createElement('input');radio.type='radio';radio.name='opt-'+t.qid;radio.value=optionRows[i].text;
        const text=document.createElement('span');text.append(...item.childNodes);
        label.append(radio,text);item.append(label);
      });
      bodyHtml=fragment.innerHTML;
    }
    let sourceUrl='';
    try{const u=new URL(t.url);if(u.protocol==='https:'&&!u.username&&!u.password)sourceUrl=u.href;}catch{}
    const sourceLabel=sourceUrl.includes('math-oge.sdamgia.ru/')?'<span class="source-badge">Решу ОГЭ · Математика</span>':t.source_name?`<span class="source-badge">${esc(t.source_name)}</span>`:t.reconstructed?'<span class="kes-badge">Восстановленное условие</span>':t.authored?'<span class="kes-badge">Тренировочная задача</span>':'';
    const sourceLink=sourceUrl?`<a class="fipi-link" href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer">Источник <span aria-hidden="true">↗</span></a>`:'';

    const extended=t.response_kind==='extended'||/^(20|21|22|23|24|25)\./.test(t.zone);
    const topics=t.classification_status==='mapped'?(t.zones||[t.zone]):t.kes;
    card.innerHTML = `
      <div class="task-head"><span class="qid">ID: ${esc(t.qid)}</span><span class="kes-badge">Темы: ${esc((topics||[]).join(', ') || '—')}</span>
        ${t.classification_status==='unmapped'?'<span class="kes-badge">Подтема не назначена</span>':''}
        ${sourceLabel}${sourceLink}</div>
      ${bodyHtml}
      ${opts ? `<div class="options">${opts}</div>` : ''}
      <div class="answer-row">
        ${extended||(t.zones||[t.zone]).some(z=>String(z).startsWith('24.'))?`<textarea id="ans-${t.qid}" maxlength="6000" aria-label="Развёрнутое решение" placeholder="${extended?'Запишите ход решения':'Запишите доказательство'}"></textarea>`:`<input type="text" aria-label="Ответ на задание" id="ans-${t.qid}" placeholder="${t.answer_format==='roots'?'Корни через ;':t.answer_format==='pairs'?'Пары (x; y) через ;':'Ваш ответ'}">`}
        <label class="guessed" ${extended?'hidden':''}><input type="checkbox" id="gu-${t.qid}"> отвечал наугад</label>
        <button class="btn green" disabled onclick="submitAnswer('${t.qid}')">${extended?'Проверить с ИИ':'✓ Ответить'}</button>
        <button class="btn gray" onclick="showSolution('${t.qid}')">${t.answer_only?'💡 Ответ по ключу':'💡 Решение'}</button>
        <button class="btn" onclick="aiSolveTask('${t.qid}')">Объяснить решение</button>
      </div>
      <div class="result-box" role="status" id="res-${t.qid}"></div>
      <div class="cause-box" id="cause-${t.qid}"></div>
      <div class="solution-box" id="sol-${t.qid}"></div>`;
    card.querySelector('input[type="text"][id^="ans-"]')?.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&!e.isComposing&&!card.querySelector('.answer-row button').disabled){
        e.preventDefault();submitAnswer(t.qid);
      }
    });
    const check=card.querySelector('.answer-row button');
    function syncSubmit(){check.disabled=!!check.dataset.busy||!visibleInput(collectAnswer(t.qid))}
    card.addEventListener('input',syncSubmit);card.addEventListener('change',syncSubmit);
    if(extended)card.classList.add('long-response');
    box.appendChild(card);
    card.querySelectorAll('.task-html img').forEach(img => { img.style.maxWidth = '100%'; img.style.height = 'auto'; img.style.verticalAlign = 'middle'; });
  });
}

function collectAnswer(qid) {
  const radio = document.querySelector(`input[name="opt-${qid}"]:checked`);
  if (radio) return radio.value;
  const inp = document.getElementById('ans-' + qid);
  return inp ? inp.value.trim() : '';
}

/* ================= МОЙ ПРОГРЕСС ================= */
async function loadProgress() {
  const wrap = document.getElementById('progress-wrap');
  wrap.innerHTML = '<div class="empty-state"><p>Загрузка статистики…</p></div>';
  let st;
  try { st = await jget(`/api/students/${CURRENT.id}/stats`); }
  catch (e) { wrap.innerHTML = `<div class="empty-state"><p>Ошибка загрузки: ${e.message}</p></div>`; return; }
  renderProgress(st);
}

function renderProgress(st) {
  const wrap = document.getElementById('progress-wrap');
  const total = st.counted;
  const cP = total ? st.correct / total * 100 : 0;
  const wP = total ? (st.counted - st.correct - st.guessed) / total * 100 : 0;
  const gP = total ? st.guessed / total * 100 : 0;
  const donutBg = total
    ? `conic-gradient(#4caf50 0 ${cP}%, #ef5350 ${cP}% ${cP + wP}%, #ffb300 ${cP + wP}% 100%)`
    : '#eee';

  /* агрегация зон до 8 разделов */
  const secAcc = {};
  SEC_NAMES = KES?.sections || SEC_NAMES;
  [...st.zones_bad, ...st.zones_good].forEach(z => {
    const s = z.code.split('.')[0];
    const d = secAcc[s] || (secAcc[s] = { a: 0, c: 0 });
    d.a += z.attempts; d.c += z.correct ?? Math.round(z.acc * z.attempts / 100);
  });
  const accBars = Object.keys(SEC_NAMES).map(s => {
    const d = secAcc[s];
    const acc = d && d.a ? Math.round(d.c / d.a * 100) : 0;
    const cls = !d || !d.a ? 'bad' : acc < 50 ? 'bad' : acc < 70 ? 'mid' : '';
    return `<div class="bar-row ${cls}"><span class="lbl">${s} ${SEC_NAMES[s]}</span><div class="track"><div class="fill" style="width:${acc}%"></div></div><span class="val">${d && d.a ? acc + '%' : '—'}</span></div>`;
  }).join('');
  const act = st.activity_sections || {};
  const maxAct = Math.max(1, ...Object.values(act));
  const actBars = Object.keys(SEC_NAMES).map(s =>
    `<div class="bar-row act"><span class="lbl">${s} ${SEC_NAMES[s]}</span><div class="track"><div class="fill" style="width:${(act[s] || 0) / maxAct * 100}%"></div></div><span class="val">${act[s] || 0} поп.</span></div>`).join('');

  /* мотивация: неделя, цель дня, теплокарта */
  const today = new Date(); const iso = d => d.toISOString().slice(0, 10);
  const dayMap = {}; (st.days || []).forEach(d => dayMap[d.date] = d.total);
  let week = 0; for (let i = 0; i < 7; i++) { const d = new Date(today); d.setDate(d.getDate() - i); week += dayMap[iso(d)] || 0; }
  const todayN = dayMap[iso(today)] || 0;
  const GOAL = 3;
  let hm = '';
  for (let i = 83; i >= 0; i--) {
    const d = new Date(today); d.setDate(d.getDate() - i);
    const n = dayMap[iso(d)] || 0;
    const l = n === 0 ? '' : n === 1 ? 'l1' : n <= 3 ? 'l2' : n <= 5 ? 'l3' : 'l4';
    hm += `<div class="${l}" title="${iso(d)}: ${n} задач"></div>`;
  }

  const zoneRow = (z, color) => `<div class="zone"><span class="zcode">${z.code}</span><span class="zname">${z.name}</span><span class="zatt">${z.attempts} поп.</span><span class="zacc" style="background:${color}">${z.acc}%</span></div>`;
  const badList = st.zones_bad.map(z => zoneRow(z, '#ef5350')).join('') || '<i>Пока недостаточно оценённых попыток.</i>';
  const goodList = st.zones_good.map(z => zoneRow(z, '#43a047')).join('') || '<i>нет</i>';
  const noneList = st.zones_none.map(z => `<div class="zone"><span class="zcode">${z.code}</span><span class="zname">${z.name}</span><span class="zatt">0 поп.</span><span class="zacc" style="background:#9e9e9e">—</span></div>`).join('') || '<i>все темы начаты</i>';
  const errList = (st.errors || []).map(e => `<div class="err-row">${e.text} — <b>${e.count}</b></div>`).join('') || '<i>ошибок с причинами пока нет</i>';

  wrap.innerHTML = `
    <div class="p-toolbar no-print">
      <button class="btn" onclick="printProgress()">🖨 Печать</button>
      <button class="btn gray" onclick="printProgressPDF()">📄 PDF</button>
      <button class="btn gray" onclick="saveProgressHTML()">💾 HTML</button>
      <button class="btn gray" onclick="loadProgress()">🔄 Обновить</button>
    </div>
    <section class="progress-dynamics" id="progress-dynamics" aria-labelledby="pd-title"></section>
    <div class="pgrid">
      <div class="pcard">
        <h3>Точность и скорость</h3>
        <div class="donut" style="background:${donutBg}"><div class="donut-hole">${st.accuracy}%</div></div>
        <div class="legend"><i style="background:#4caf50"></i>верно ${st.correct}<i style="background:#ef5350"></i>ошибки ${st.counted - st.correct - st.guessed}<i style="background:#ffb300"></i>наугад ${st.guessed}</div>
        <div class="kpi" style="margin-top:10px">
          <div class="box"><b>${fmtT(st.avg_time_sec)}</b><small>среднее время</small></div>
          <div class="box"><b>${st.total}</b><small>оценено попыток</small></div>
          <div class="box"><b>${st.pending_checks || 0}</b><small>ожидают проверки</small></div>
        </div>
      </div>
      <div class="pcard"><h3>Точность по разделам банка (% верных)</h3>${accBars}</div>
      <div class="pcard"><h3>Активность по разделам банка (попыток)</h3>${actBars}</div>
      <div class="pcard">
        <h3>🔥 Активность и мотивация</h3>
        <div class="kpi">
          <div class="box"><b>${st.streak} дн.</b><small>серия подряд</small></div>
          <div class="box"><b>${week}</b><small>задач за неделю</small></div>
        </div>
        <div class="goal">Дней посещений: ${(st.visit_days||[]).length} · Активное время (оценка): ${Math.round((st.active_seconds||0)/60)} мин<br>Решений открыто: ${st.events?.solution||0} · Запросов ИИ: ${st.events?.ai_help||0}<br>Цель дня: ${GOAL} задачи · сделано ${todayN}
          <div class="track"><div class="fill" style="width:${Math.min(100, todayN / GOAL * 100)}%"></div></div>
        </div>
        <div style="font-size:12px;color:#777;margin-top:10px">Последние 12 недель:</div>
        <div class="hm">${hm}</div>
      </div>
    </div>
    <div class="pgrid" style="margin-top:15px">
      <div class="pcard"><h3>⚠️ Тревожные зоны (худшие сверху)</h3><div class="zones">${badList}</div></div>
      <div class="pcard"><h3>✅ Самые успешные зоны</h3><div class="zones">${goodList}</div></div>
      <div class="pcard"><h3>⬜ Не приступал к решению</h3><div class="zones">${noneList}</div></div>
      <div class="pcard"><h3>🎯 Мои ошибки</h3>${errList}<div class="err-row" style="margin-top:6px">Угадываний: <b>${st.guessed}</b></div></div>
    </div>
    <div class="ai-block">
      <h3>Расписание и ИИ-рекомендации</h3>
      <p class="v6-plan-caption">ИИ поможет выбрать темы по твоим ошибкам и распределить подготовку на неделю.</p>
      <div class="v6-plan-actions">
        <button class="btn" id="open-my-plan" aria-expanded="false" aria-controls="planner-wrap" onclick="togglePlanner()">Создать план</button>
        <button class="btn gray" id="plan-discuss" onclick="discussSavedPlan()" hidden>Обсудить план с ИИ</button>
      </div>
      <div id="pending-attempts"></div>
      <section class="progress-questions"><h4>Спросить о моих результатах</h4>
        <div class="tutor-quick">${STATS_QUESTIONS.map((q,i)=>`<button type="button" onclick="tutorQuick(STATS_QUESTIONS[${i}])">${esc(q)}</button>`).join('')}</div>
      </section>
    </div><section id="planner-wrap" class="embedded-planner" hidden aria-label="Мой план"></section><section class="pcard v6-history" id="study-history"><h3>Учебный портрет</h3><p>Загрузка…</p></section>`;
  ProgressCharts.mount(document.getElementById('progress-dynamics'), st.daily_history ?? st.days, st.counted);
  renderStudyHistory();
}

let TUTOR_HISTORY=[], TUTOR_QID=null;

/* ---------- печать прогресса ---------- */
const REPORT_CSS = `body{font-family:'Segoe UI',sans-serif;padding:20px;font-size:12px;color:#222}
h2,h3{margin:8px 0}.pgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.pcard{border:1px solid #bbb;border-radius:6px;padding:8px;break-inside:avoid}
.pcard h3{font-size:13px;margin:0 0 6px}
.bar-row{display:flex;align-items:center;margin:3px 0;font-size:11px}
.bar-row .lbl{width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar-row .track{flex:1;background:#eee;height:10px;border-radius:4px}
.bar-row .fill{height:10px;border-radius:4px;background:#667eea}
.bar-row.bad .fill{background:#ef5350}.bar-row.mid .fill{background:#ffb300}.bar-row.act .fill{background:#26a69a}
.bar-row .val{width:55px;text-align:right}
.zone{display:flex;gap:6px;align-items:center;margin:2px 0;font-size:11px}
.zcode{font-weight:700;min-width:30px}.zname{flex:1}.zatt{color:#888}
.zacc{color:#fff;padding:0 6px;border-radius:8px;font-size:10px}
.err-row{margin:2px 0;font-size:11px}
.donut{width:110px;height:110px;border-radius:50%;position:relative;margin:0 auto}
.donut-hole{position:absolute;inset:22px;background:#fff;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700}
.legend{font-size:11px;text-align:center;margin-top:6px}.legend i{display:inline-block;width:9px;height:9px;margin:0 3px 0 8px}
.kpi{display:flex;gap:8px;justify-content:center}.kpi .box{border:1px solid #ccc;border-radius:6px;padding:4px 10px;text-align:center}
.kpi .box b{display:block;font-size:16px}.kpi .box small{font-size:10px;color:#777}
.goal{font-size:11px;margin-top:6px}.goal .track{height:8px;background:#eee;border-radius:4px;margin-top:3px}.goal .fill{height:8px;background:#40c463;border-radius:4px}
.hm{display:grid;grid-template-rows:repeat(7,9px);grid-auto-flow:column;gap:2px;margin-top:6px}
.hm div{width:9px;height:9px;border-radius:2px;background:#ebedf0}
.hm .l1{background:#9be9a8}.hm .l2{background:#40c463}.hm .l3{background:#30a14e}.hm .l4{background:#216e39}
.ai-block{border:1px solid #bbb;border-radius:6px;padding:8px;margin-top:10px;break-inside:avoid}
.ai-text{white-space:pre-wrap;font-size:12px}` + ProgressCharts.printCSS;

function progressPrintHTML() {
  const wrap = document.getElementById('progress-wrap').cloneNode(true);
  wrap.querySelectorAll('.no-print').forEach(n => n.remove());
  return wrap.innerHTML;
}
function openPrint(html, title) {
  const w = window.open('', '_blank');
  w.document.write(`<html><head><meta charset="utf-8"><title>${title}</title><style>${REPORT_CSS}</style></head><body>${html}<script>window.onload=()=>window.print()<\/script></body></html>`);
  w.document.close();
}
function printProgress() {
  openPrint(`<h2>Мой прогресс: ${esc(CURRENT.name)}</h2><p>Сформировано: ${new Date().toLocaleString('ru-RU')}</p>` + progressPrintHTML(), 'Мой прогресс');
}
function printProgressPDF() { alert('В открывшемся диалоге печати выберите «Сохранить как PDF».'); printProgress(); }
function saveProgressHTML() {
  const html = '<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Мой прогресс</title><style>' + REPORT_CSS + '</style></head><body>' +
    `<h2>Мой прогресс: ${esc(CURRENT.name)}</h2><p>Сформировано: ${new Date().toLocaleString('ru-RU')}</p>` + progressPrintHTML() + '</body></html>';
  const b = new Blob([html], { type: 'text/html;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(b);
  a.download = 'progress_' + new Date().toISOString().slice(0, 10) + '.html';
  a.click(); URL.revokeObjectURL(a.href);
}

// Initialization is handled by platform-v2.js.
