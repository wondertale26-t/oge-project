/* Personal weekly planner. The server chooses conflict-free slots and saves them per account. */
const dayNames=['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
let plannerState=null, plannerChatHistory=[], plannerChatBusy=false;
function planLabel(hasPlan){
  const btn=$('open-my-plan'),discuss=$('plan-discuss');if(!btn||!discuss)return;
  btn.dataset.saved=String(hasPlan);
  if(btn.getAttribute('aria-expanded')!=='true')btn.textContent=hasPlan?'Открыть мой план':'Создать план';
  discuss.hidden=!hasPlan;
}
async function syncPlanLabel(){
  const btn=$('open-my-plan');if(!btn)return;
  try{const saved=await api2('/api/v2/planner');if(btn===$('open-my-plan') && !btn.dataset.saved)planLabel(!!saved.plan?.length);}catch{}
}
async function discussSavedPlan(){
  if($('planner-wrap')?.hidden)await togglePlanner();
  $('plan-ai')?.click();
}
async function togglePlanner(){const w=$('planner-wrap'),b=$('open-my-plan');if(!w||!b)return;const open=w.hidden;w.hidden=!open;b.setAttribute('aria-expanded',String(open));b.textContent=open?'Скрыть мой план':b.dataset.saved==='true'?'Открыть мой план':'Создать план';if(open){if(!w.dataset.loaded){await loadPlanner();if(w.querySelector('#week-grid'))w.dataset.loaded='1';}if(!w.hidden)w.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});}}
async function loadPlanner(){const wrap=$('planner-wrap');if(!wrap)return;wrap.innerHTML='<p>Загрузка расписания…</p>';try{plannerState=await api2('/api/v2/planner');planLabel(!!plannerState.plan?.length);renderPlanner();}catch(e){wrap.textContent=e.message;}}
function renderPlanner() {
  const w=$('planner-wrap'),s=plannerState.settings;
  w.innerHTML=`
    <section class="variant-hero planner-overview">
      <div><span class="eyebrow">ПЕРСОНАЛЬНАЯ ПОДГОТОВКА</span>
      <h2>Мой план на неделю</h2><p>Добавь школьные уроки, кружки и другие дела. Найдём свободные окна и распределим темы.</p></div>
      <div class="hero-math" aria-hidden="true">▦</div>
    </section>
    <section class="card v2-card planner-avail">
      <h3>1. Когда ты занят?</h3>
      <p>Добавь повторяющиеся занятия, например школу с 08:00 до 15:00.</p>
      <div id="busy-list" class="busy-list"></div>
      <button class="btn gray" id="busy-add" type="button">+ Добавить занятие</button>
    </section>
    <section class="card v2-card planner-prefs">
      <h3>2. Как тебе удобно заниматься?</h3>
      <div class="planner-days" role="group" aria-label="Удобные дни недели">${dayNames.map((n,i)=>`<label><input type="checkbox" class="preferred-day" value="${i}" aria-label="${n}" ${s.preferred_days.includes(i)?'checked':''}>${n.slice(0,2)}</label>`).join('')}</div>
      <div class="planner-inputs">
        <label>Не раньше<input id="plan-start" type="time" value="${esc(s.start)}"></label>
        <label>Не позже<input id="plan-end" type="time" value="${esc(s.end)}"></label>
        <label>Минут на занятие<input id="plan-minutes" type="number" min="15" max="120" value="${s.minutes}"></label>
        <label>Занятий в неделю<input id="plan-count" type="number" min="1" max="7" value="${s.sessions}"></label>
      </div>
      <div class="v2-actions"><button class="btn" id="plan-create" type="button">Подобрать время и сохранить</button>
      <button class="btn gray" id="plan-ai" type="button">✦ Обсудить план с ИИ</button></div>
      <p id="plan-error" role="status"></p>
    </section>
    <section class="card v2-card planner-calendar">
      <h3>3. Твоя учебная неделя</h3>
      <div class="week-grid" id="week-grid"></div>
      <p id="plan-notice" role="status"></p>
    </section>
    <section class="card v2-card planner-chat" id="planner-chat">
      <div class="planner-chat-heading"><span class="mode-icon" aria-hidden="true">✦</span><div><h3>4. Персональный помощник</h3>
      <p>Обсуди свой график, нагрузку и слабые темы. ИИ учитывает расписание из формы и твою статистику. Подсказки не меняют план.</p></div></div>
      <div class="planner-chat-log" id="planner-chat-log" role="log" aria-live="polite"></div>
      <div class="planner-chat-quick">${['Когда лучше заниматься?','Какие темы поставить первыми?','Как распределить нагрузку?','Где оставить время на повторение?'].map(q=>`<button type="button" class="btn gray" data-prompt="${esc(q)}">${esc(q)}</button>`).join('')}</div>
      <form class="planner-chat-compose" id="planner-chat-form"><input id="planner-chat-input" maxlength="4000" placeholder="Например, по средам мне удобнее заниматься вечером…" aria-label="Вопрос о плане"><button class="btn" id="planner-chat-send" type="submit">Отправить</button></form>
      <p class="planner-chat-note">ИИ предлагает изменения, но не сохраняет их без твоего решения. Для обновления графика используй поля выше.</p>
    </section>`;
  for (const b of s.busy||[]) addBusyRow(b);
  $('busy-add').onclick=()=>addBusyRow().querySelector('select').focus();
  $('plan-create').onclick=savePlanner;
  $('plan-ai').onclick=()=>{
    $('planner-chat').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'});
    $('planner-chat-input').focus({preventScroll:true});
  };
  renderWeek();initPlannerChat();
}
function addBusyRow(b={day:0,start:'08:00',end:'15:00',title:''}) {
  const row=document.createElement('div');
  row.className='busy-row';
  row.innerHTML=`
    <label class="busy-field busy-day"><span>День</span><select>${dayNames.map((n,i)=>`<option value="${i}" ${i===b.day?'selected':''}>${n}</option>`).join('')}</select></label>
    <label class="busy-field busy-start"><span>Начало</span><input type="time" value="${esc(b.start)}"></label>
    <label class="busy-field busy-end"><span>Конец</span><input type="time" value="${esc(b.end)}"></label>
    <label class="busy-field busy-title"><span>Занятие</span><input type="text" maxlength="80" placeholder="Например, школа" value="${esc(b.title)}"></label>
    <button class="btn gray busy-drop" type="button" aria-label="Удалить занятие">×</button>`;
  const button=row.querySelector('button');
  button.onclick=()=>{
    const next=row.nextElementSibling||row.previousElementSibling;
    row.remove();
    (next?.querySelector('select')||$('busy-add')).focus();
  };
  $('busy-list').append(row);
  return row;
}
function readPlannerSettings(){const busy=[...document.querySelectorAll('.busy-row')].map(row=>{const [d,a,b,t]=row.querySelectorAll('select,input');return {day:Number(d.value),start:a.value,end:b.value,title:t.value||'Занятие'};});const settings={busy,preferred_days:[...document.querySelectorAll('.preferred-day:checked')].map(e=>Number(e.value)),start:$('plan-start').value,end:$('plan-end').value,minutes:Number($('plan-minutes').value),sessions:Number($('plan-count').value)};if(!settings.preferred_days.length)throw Error('Выбери хотя бы один день.');if(!settings.start||!settings.end||settings.start>=settings.end||busy.some(b=>!b.start||!b.end||b.start>=b.end))throw Error('Проверь начало и конец всех интервалов.');return settings;}
async function savePlanner(){const err=$('plan-error'),bt=$('plan-create');err.textContent='';bt.disabled=true;try{const settings=readPlannerSettings();plannerState=await api2('/api/v2/planner',settings);renderWeek();planLabel(!!plannerState.plan?.length);plannerChatHistory=[];initPlannerChat();err.textContent='План сохранён.';}catch(e){err.textContent=e.message;}finally{bt.disabled=false;}}
function renderWeek(){const plans=plannerState.plan||[],busy=plannerState.settings.busy||[];$('week-grid').innerHTML=dayNames.map((n,i)=>`<article class="week-day"><h4>${n}</h4>${busy.filter(x=>x.day===i).sort((a,b)=>a.start.localeCompare(b.start)).map(b=>`<div class="busy-event"><b>${esc(b.start)}–${esc(b.end)}</b><span>${esc(b.title)}</span></div>`).join('')}${plans.filter(x=>x.day===i).map(x=>`<div class="study-event"><b>${esc(x.start)}–${esc(x.end)}</b><span>${esc(x.topic)}</span></div>`).join('')||'<p>Нет подготовки</p>'}</article>`).join('');$('plan-notice').textContent=plannerState.missing?`Не удалось разместить ${plannerState.missing} занятий. Расширь время или выбери другие дни.`:plans.length?'Расписание сохранено. Можно обсудить и скорректировать его с ИИ.':'Заполни график, чтобы получить план.';}
function initPlannerChat(){const log=$('planner-chat-log');if(!log)return;log.replaceChildren();if(!plannerChatHistory.length)planBubble('assistant','Заполни удобные дни и время выше. Задай вопрос о графике до или после сохранения.');for(const m of plannerChatHistory)planBubble(m.role,m.content);$('planner-chat-form').onsubmit=e=>{e.preventDefault();sendPlannerChat();};document.querySelectorAll('.planner-chat-quick button').forEach(b=>b.onclick=()=>sendPlannerChat(b.dataset.prompt));}
function planBubble(role,text){const el=document.createElement('div');el.className='planner-bubble '+role;el.textContent=text;if(role==='assistant')formatMath(el);const log=$('planner-chat-log');log.append(el);log.scrollTop=log.scrollHeight;return el;}
async function sendPlannerChat(prompt){
  if(plannerChatBusy||!CURRENT||EXAM?.status==='active')return;
  const input=$('planner-chat-input'),btn=$('planner-chat-send');
  const msg=String(prompt||input?.value||'').trim();if(!input||!btn||!msg)return;
  input.value='';planBubble('user',msg);
  const bubble=planBubble('assistant','Сверяю свободное время и темы…');
  plannerChatBusy=true;btn.disabled=true;const originalLabel=btn.textContent;btn.textContent='Ждём ответ…';
  try{
    const r=await api2('/api/v2/tutor',{message:msg,mode:'planner',draft:readPlannerSettings(),history:plannerChatHistory.slice(-8)});
    bubble.textContent=r.answer;
    plannerChatHistory.push({role:'user',content:msg},{role:'assistant',content:r.answer});
    plannerChatHistory=plannerChatHistory.slice(-16);formatMath(bubble);
  }catch(e){
    bubble.textContent=e.message;
    if(input.isConnected&&!input.value)input.value=msg;
    if(/недоступ|подключ|fetch|network/i.test(e.message)){
      const recover=document.createElement('button');recover.type='button';recover.className='btn gray tutor-error-action';
      recover.textContent='Настройки ИИ';recover.onclick=()=>window.showAISettings();bubble.append(document.createElement('br'),recover);
    }
  }finally{
    plannerChatBusy=false;btn.disabled=false;btn.textContent=originalLabel;
    const log=$('planner-chat-log');if(log)log.scrollTop=log.scrollHeight;
  }
}

async function renderStudyHistory(){const box=$('study-history');if(!box)return;try{const h=await api2('/api/v2/history');box.innerHTML=`<h3>Учебный портрет</h3><p>Учебные вопросы помогают локальному ИИ учитывать трудности. Хранятся ограниченно, до 90 дней.</p><div class="v2-actions"><button class="btn" id="refresh-study-portrait">Обновить учебный портрет с ИИ</button><button class="btn gray" id="clear-study-notes">Очистить заметки ИИ</button></div><p id="study-portrait" style="white-space:pre-wrap"></p>`;formatMath($('study-portrait'),h.portrait?.summary||'Учебный портрет пока не создан.');$('refresh-study-portrait').onclick=async()=>{const b=$('refresh-study-portrait');b.disabled=true;try{const r=await api2('/api/v2/history/portrait',{});formatMath($('study-portrait'),r.summary);}catch(e){$('study-portrait').textContent=e.message;}finally{b.disabled=false;}};$('clear-study-notes').onclick=async()=>{await fetch('/api/v2/history/notes',{method:'DELETE'});renderStudyHistory();};}catch(e){box.textContent=e.message;}}
