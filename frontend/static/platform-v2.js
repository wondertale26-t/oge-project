/* New application controller; legacy UI renderers remain for catalog and progress. */
const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api2(url,body,method){
  const r=await fetch(url,{method:method||(body===undefined?'GET':'POST'),headers:{'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)}),cache:'no-store'});
  let data;try{data=await r.json()}catch{data={detail:'Ошибка сервера'}}
  if(!r.ok)throw new Error(typeof data.detail==='string'?data.detail:(data.detail?.[0]?.msg||`Ошибка ${r.status}`).replace(/^Value error, /,''));return data;
}
let selectedZone=null, EXAM=null, VARIANT=null, examTimer=null, lastInput=Date.now(), loaded=false, tutorBusy=false, selectedContext=null, viewObserver=null;
const $=id=>document.getElementById(id);
for(const id of ['reg-grade','reg-letter']){
  $(id).onchange=()=>{
    const cls=$('reg-grade').value+$('reg-letter').value;
    $('reg-class').value=cls;$('grade-result').value=cls;
  };
}
const track=(kind,qid=null,seconds=0)=>CURRENT&&api2('/api/v2/event',{kind,qid,seconds}).catch(()=>{});
async function initV2(){
  setupSplitter();
  try{
    const s=await api2('/api/v2/session');
    if(s.role==='student'){CURRENT=s;await enterApp();}
    else if(s.role==='teacher'){location.replace('/teacher.html');}
    else $('login-screen').style.display='flex';
  }catch(e){$('login-screen').style.display='flex';$('login-error').textContent=e.message;}
}
let registering=false;
function authMode(on){
  registering=on;
  $('register-fields').hidden=!on;$('practice-login-hint').hidden=!on;
  $('auth-login').classList.toggle('active',!on);$('auth-register').classList.toggle('active',on);
  $('auth-login').setAttribute('aria-pressed',String(!on));$('auth-register').setAttribute('aria-pressed',String(on));
  $('auth-submit').textContent=on?'Создать аккаунт':'Войти';
  $('student-login-label').textContent=on?'Логин':'Логин';
  const user=$('student-login'),password=$('student-password');
  user.readOnly=false;
  user.value=on?'student-'+Array.from(crypto.getRandomValues(new Uint8Array(4)),x=>x.toString(16).padStart(2,'0')).join(''):'';
  password.value='';password.autocomplete=on?'new-password':'current-password';password.minLength=on?8:0;
  $('login-error').textContent='';
}
async function loginStudent(){
  $('login-error').textContent='';$('auth-submit').disabled=true;
  const create=registering;
  try{
    const d={login:$('student-login').value,password:$('student-password').value};
    if(create)d.cls=$('reg-class').value;
    CURRENT=await api2(create?'/api/v2/register':'/api/v2/login',d);
    $('student-password').value='';await enterApp();
  }catch(e){$('login-error').textContent=e.message;}
  finally{$('auth-submit').disabled=false;}
}
async function logout(){try{await api2('/api/v2/logout',{});}finally{location.reload();}}
function refreshModelBadge(){return window.ogeAIStatus();}
async function loadCatalogue(){
  [TASKS,KES,CAUSES]=await Promise.all([api2('/api/tasks'),api2('/api/kes'),api2('/api/causes')]);
  loaded=true;
  const count=$('total-tasks-count');
  count.textContent=String(TASKS.length);count.parentElement.hidden=false;
  renderTree();resetContent();
}
async function enterApp(){
  $('login-screen').style.display='none';$('teacher-link').hidden=false;
  $('teacher-link').onclick=async e=>{e.preventDefault();try{if(EXAM?.status==='active')await saveExamInput();await api2('/api/v2/logout',{});location.assign('/teacher.html')}catch(err){notifyStudent(err.message)}};$('global-tutor').hidden=false;$('app').style.display='flex';Object.assign($('app').style,{flexDirection:'column',flex:'1',minHeight:'0'});
  $('student-badge').style.display='inline-block';$('student-badge').textContent='👤 '+CURRENT.name+' · '+CURRENT.cls;$('logout-btn').style.display='inline-block';
  refreshModelBadge();track('visit');
  try{const active=await api2('/api/v2/exam/current');if(active){EXAM=active;examOffset=EXAM.server_now*1000-Date.now();showTab('variants',$('variants-tab'));renderExam();return;}
    await loadCatalogue();renderVariantHome();loadHomework();
  }catch(e){notifyStudent(e.message);}
}
function showTab(id,btn){
  if(EXAM?.status==='active'&&id!=='variants')return;
  document.querySelectorAll('.nav-tab').forEach(t=>{t.classList.remove('active');if(t===btn)t.setAttribute('aria-current','page');else t.removeAttribute('aria-current');});document.querySelectorAll('.tab-content').forEach(t=>t.classList.remove('active'));btn?.classList.add('active');$('tab-'+id)?.classList.add('active');
  if(id==='progress'&&CURRENT){loadProgress();track('tab_progress');}
  if(id==='tasks')track('tab_catalog');if(id==='variants'&&!EXAM){track('tab_variants');renderVariantHome();}
}
const originalSelectZone=selectZone;selectZone=function(code,el){exitPractice(false);selectedZone=code;originalSelectZone(code,el);};
const originalRenderTasks=renderTasks;
renderTasks=function(list){originalRenderTasks(list);if(viewObserver)viewObserver.disconnect();viewObserver=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting){track('task_open',e.target.id.slice(5));e.target.dataset.t0=Date.now();viewObserver.unobserve(e.target);}}, {threshold:.25});document.querySelectorAll('#tasks-list .task-card').forEach(c=>{viewObserver.observe(c);c.querySelectorAll('.task-html img,.task-images img').forEach((im,i)=>{im.tabIndex=0;im.title='Нажмите, чтобы спросить ИИ об изображении';im.style.cursor='help';const ask=()=>im.click();im.addEventListener('keydown',e=>{if(e.key==='Enter')ask();});});});};
async function submitAnswer(qid){
  const card=$('card-'+qid),res=$('res-'+qid);
  const button=card?.querySelector('.answer-row button');if(!res||!button||button.disabled)return;
  const user=collectAnswer(qid),guessed=$('gu-'+qid)?.checked;
  if(!visibleInput(user)){
    res.className='result-box pending';res.style.display='block';
    res.textContent=$('gu-'+qid)?.closest('label')?.hidden?'Запишите ход решения.':'Введите ответ.';
    (card.querySelector('input[type="radio"]')||$('ans-'+qid))?.focus();
    return;
  }
  button.dataset.busy='1';button.disabled=true;res.className='result-box';res.style.display='block';res.textContent='Проверка…';$('cause-'+qid).style.display='none';
  try{const r=await api2('/api/v2/submit',{qid,variant_code:practiceMode&&VARIANT?VARIANT.code:null,zone:selectedZone,user_answer:user,is_guessed:guessed,time_spent_sec:Math.min(86400,Math.max(0,Math.round((Date.now()-Number(card.dataset.t0))/1000)))});
    res.className='result-box '+(r.status==='correct'?'ok':r.status==='incorrect'?'bad':'pending');renderAnswerResult(res,r);if(practiceMode&&VARIANT)markPractice(qid,r.status);
    if(r.status==='pending'&&r.source!=='manual-extended'){const b=document.createElement('button');b.className='btn';b.textContent='Повторить проверку';b.onclick=async()=>{b.disabled=true;try{const x=await api2('/api/v2/attempt/'+r.attempt_id+'/retry',{});renderAnswerResult(res,x);if(practiceMode&&VARIANT)markPractice(qid,x.status);if(x.status==='pending')res.append(' ',b);}catch(e){notifyStudent(e.message);}finally{b.disabled=false;}};res.append(' ',b);}
    
  }catch(e){res.textContent=e.message;}finally{delete button.dataset.busy;button.disabled=!visibleInput(collectAnswer(qid));card.dataset.t0=Date.now();}
}
function renderAnswerResult(res,r){
  const qid=res.id.slice(4);
  res.className='result-box '+(r.status==='correct'?'ok':r.status==='incorrect'?'bad':'pending');
  if(r.status==='pending'){
    res.textContent='Ожидает проверки.'+(r.comment?' '+r.comment:'');
    return;
  }
  res.textContent=r.status==='correct'?'Верно.':'Неверно.';
  if(r.source==='ai-extended'){res.textContent=r.comment;window.typesetTaskMath?.(res)}
  if(r.status!=='incorrect')return;
  const prompt=document.createElement('div');prompt.className='review-prompt';
  const question=document.createElement('span');question.textContent='Разобрать задание?';
  const yes=document.createElement('button'),no=document.createElement('button');
  for(const button of [yes,no])button.type='button';
  yes.className='btn';yes.textContent='Да';
  no.className='btn gray';no.textContent='Нет';
  yes.onclick=()=>{
    prompt.remove();tutorOpen(qid);
    const val=collectAnswer(qid);
    const detail=val&&!r.open_tutor?' Мой ответ: '+val.slice(0,600)+'.':'';
    sendTutorMessage('Разбери задание коротко. Покажи, как найти верный ответ.'+detail);
  };
  no.onclick=()=>prompt.remove();
  prompt.append(question,yes,no);res.append(prompt);
  if(r.ask_cause){
    const button=document.createElement('button');button.type='button';button.className='reason-toggle';
    button.textContent='Отметить причину ошибки';
    button.onclick=()=>{button.remove();showCausePicker(qid,r.attempt_id);};res.append(button);
  }
}
const CAUSE_SHORT=[[1,'Невнимательность или ошибка в записи'],[2,'Не знал формулу / не понял способ решения'],[3,'Ошибка в вычислениях'],[10,'Другая причина']];
function showCausePicker(qid,aid){const box=$('cause-'+qid);box.style.display='block';box.dataset.attempt=aid;box.innerHTML='<b>Что помешало решить задачу?</b><p class="cause-sub">Это необязательно — помогает подобрать практику.</p>'+CAUSE_SHORT.map(([id,label])=>`<label><input type="radio" name="cause-${qid}" value="${id}"> ${esc(label)}</label>`).join('')+`<input hidden id="freetext-${qid}" maxlength="500" placeholder="Напишите свою причину"><div class="v2-actions"><button class="btn" onclick="saveWithCause('${qid}',false)">Сохранить</button> <button class="btn gray" onclick="saveWithCause('${qid}',true)">Пропустить</button></div>`;box.addEventListener('change',()=>{$('freetext-'+qid).hidden=box.querySelector('input[type=radio]:checked')?.value!=='10';});}
async function saveWithCause(qid,skip){const b=$('cause-'+qid);if(skip){b.style.display='none';return;}const r=b.querySelector('input[type=radio]:checked');if(!r){notifyStudent('Выберите причину');return;}const free=r.value==='10'?$('freetext-'+qid).value.trim():'';if(r.value==='10'&&!free){notifyStudent('Укажите свою причину');return;}try{await api2('/api/v2/cause',{attempt_id:Number(b.dataset.attempt),cause_id:Number(r.value),free});b.style.display='none';}catch(e){notifyStudent(e.message);}}
async function showSolution(qid){const b=$('sol-'+qid);b.style.display='block';b.textContent='Загрузка…';try{const r=await api2('/api/v2/task/'+encodeURIComponent(qid)+'/solution');const header=document.createElement('b');header.textContent=r.prototype?'Решение прототипа — ответ может отличаться от текущего задания.':r.incomplete?'Неполное условие.':r.answer_only?'Ключ источника':'Решение';const body=document.createElement('div');if(r.html)body.innerHTML=r.solution;else body.textContent=r.solution;b.replaceChildren(header,body);
  if(r.answer_only){
    const steps=document.createElement('p');steps.textContent='Готовим пошаговый разбор…';b.append(steps);
    try{const x=await api2('/api/v2/tutor',{qid,message:'Дай пошаговое решение этого задания. Если есть числовой ключ, проверь результат по нему.'});steps.textContent='Разбор ИИ · '+x.answer;window.typesetTaskMath?.(steps)}
    catch(e){steps.textContent=e.message}
  }}catch(e){b.textContent=e.message;}}
async function getRecommend(){tutorOpen(null);sendTutorMessage('Проанализируй мои ошибки и предложи три конкретные рекомендации.');}
async function saveSchedule(){try{await api2('/api/v2/schedule',{schedule:$('student-schedule').value});notifyStudent('Расписание сохранено');}catch(e){notifyStudent(e.message);}}
const progressOld=renderProgress;
renderProgress=function(st){progressOld(st);syncPlanLabel();const b=$('pending-attempts');if(b&&st.pending_checks){b.textContent=`Ожидают проверки: ${st.pending_checks}`;api2('/api/v2/pending').then(xs=>xs.forEach(x=>{const bt=document.createElement('button');bt.className='btn gray';bt.textContent='Повторить ID '+x.qid;bt.onclick=async()=>{bt.disabled=true;try{await api2('/api/v2/attempt/'+x.id+'/retry',{});loadProgress();}catch(e){notifyStudent(e.message);bt.disabled=false;}};b.append(' ',bt);})).catch(()=>{});}};
const STATS_QUESTIONS=['Где я чаще ошибаюсь?','Какие темы уже получаются?','Что изменилось за неделю?','Как часто я занимаюсь?'];
function taskQuestions(qid){
 const t=TASKS.find(x=>x.qid===qid)||VARIANT?.tasks?.find(x=>x.qid===qid);
 const n=Number(String(t?.zone||'').split('.')[0]);
 const method=[9,20,21].includes(n)?'Как составить уравнение?':[11,15,16,17,18,22,23,24,25].includes(n)?'Как читать график или рисунок?':[1,2,3,4,5,12,14].includes(n)?'Как выбрать формулу?':'Какое правило применить?';
 return ['С чего начать без ответа?',method,'Где легко ошибиться?','Как проверить мой ответ?'];
}
function openContextTutor(){
 if ($('tab-progress').classList.contains('active') && $('planner-wrap') && !$('planner-wrap').hidden && $('planner-chat-input')) {
    $('plan-ai').click();return;
 }
 if ($('tab-tasks').classList.contains('active')) {
    const list=$('tasks-list').getBoundingClientRect();
    const card=[...document.querySelectorAll('#tasks-list .task-card')].find(el=>{
      const r=el.getBoundingClientRect();return r.top<list.bottom && r.bottom>list.top+40;
    });
    if(card){tutorOpen(card.id.slice(5));return;}
 }
 tutorOpen(null);
}
const histories=new Map();let tutorKey='stats',tutorEpoch=0,tutorReturnFocus=null;
const tutorBackground=()=>document.querySelectorAll('body > header, #app, body > footer');
function addTutor(who,txt){const el=document.createElement('div');el.className='tutor-message '+who;el.textContent=txt;$('tutor-messages').append(el);$('tutor-messages').scrollTop=$('tutor-messages').scrollHeight;return el;}
function setQuick(qs){$('tutor-quick').replaceChildren(...qs.map(q=>{const b=document.createElement('button');b.textContent=q;b.onclick=()=>sendTutorMessage(q);return b;}));}
function tutorOpen(qid){if(!CURRENT||EXAM?.status==='active')return;const modal=$('tutor-modal');if(!modal.classList.contains('open'))tutorReturnFocus=document.activeElement;const key=qid||'stats';if(key!==tutorKey||!$('tutor-modal').classList.contains('open')){tutorEpoch++;if(key!==tutorKey){clearQuote();$('tutor-input').value='';}
  tutorKey=key;
  document.querySelector('.tutor-brand small').textContent=qid?'Разбор задания · ID '+qid:'Моя статистика и прогресс';TUTOR_QID=qid||null;TUTOR_HISTORY=histories.get(key)||[];$('tutor-messages').replaceChildren();if(!TUTOR_HISTORY.length)addTutor('assistant',qid?'Выбери подсказку или задай свой вопрос.':'Выбери вопрос о своих результатах.');for(const m of TUTOR_HISTORY){const e=addTutor(m.role,m.content);if(m.role==='assistant')formatMath(e);if(m.quote)e.prepend(quoteBox(m.quote));}}
  setQuick(qid?taskQuestions(qid):STATS_QUESTIONS);modal.classList.add('open');modal.setAttribute('aria-hidden','false');tutorBackground().forEach(e=>e.inert=true);$('tutor-input').focus({preventScroll:true});}
function tutorClose(){
 const modal=$('tutor-modal');if(!modal.classList.contains('open'))return;
 tutorAbort?.abort();tutorEpoch++;clearQuote();
 tutorBackground().forEach(e=>e.inert=false);modal.classList.remove('open');modal.setAttribute('aria-hidden','true');
 const previous=tutorReturnFocus;tutorReturnFocus=null;
 if(previous&&previous!==document.body&&previous.isConnected&&previous.getClientRects().length)previous.focus({preventScroll:true});
 else if(!$('global-tutor').hidden)$('global-tutor').focus({preventScroll:true});
}
document.addEventListener('keydown',e=>{
 const modal=$('tutor-modal');if(e.defaultPrevented||!modal.classList.contains('open')||document.getElementById('ai-settings-dialog')?.open)return;
 if(e.key==='Escape'){e.preventDefault();tutorClose();return;}
 if(e.key!=='Tab')return;
 const items=[...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),a[href],select:not(:disabled),textarea:not(:disabled)')].filter(el=>el.getClientRects().length);
 const first=items[0],last=items.at(-1),active=document.activeElement;
 if(e.shiftKey&&(active===first||!modal.contains(active))){e.preventDefault();last?.focus();}
 else if(!e.shiftKey&&(active===last||!modal.contains(active))){e.preventDefault();first?.focus();}
});
$('tutor-modal').addEventListener('click',e=>{if(e.target===$('tutor-modal'))tutorClose();});
function aiSolveTask(qid){tutorOpen(qid);sendTutorMessage('Реши текущее задание коротко и понятно: идея, необходимые шаги и ответ. Используй только его условие.');}
function tutorQuick(t){tutorOpen(null);sendTutorMessage(t);}
let tutorAbort=null;
async function sendTutorMessage(override){if(tutorBusy||EXAM?.status==='active')return;let msg=String(override||$('tutor-input').value).trim();if(!msg)return;const quote=selectedContext;clearQuote();$('tutor-input').value='';const key=tutorKey,epoch=tutorEpoch,history=[...TUTOR_HISTORY],qid=TUTOR_QID;const user=addTutor('user',msg);if(quote)user.prepend(quoteBox(quote));const pending=addTutor('assistant','Думаю…');tutorBusy=true;$('global-tutor').classList.add('thinking');pending.classList.add('thinking-message');tutorAbort=new AbortController();$('tutor-send').textContent='Стоп';$('tutor-send').type='button';$('tutor-send').onclick=()=>tutorAbort?.abort();let answer='',buf='',done=false;
  try{const r=await fetch('/api/v2/tutor/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:msg,qid,quote,history:history.slice(-8).map(({role,content})=>({role,content}))}),signal:tutorAbort.signal});if(!r.ok){const e=await r.json();throw new Error(e.detail||'ИИ недоступен');}if(!r.body)throw new Error('Поток недоступен');const reader=r.body.getReader(),decoder=new TextDecoder();while(true){const {value,done:eof}=await reader.read();if(eof)break;buf+=decoder.decode(value,{stream:true});let split;while((split=buf.indexOf('\n\n'))>=0){const frame=buf.slice(0,split);buf=buf.slice(split+2);if(!frame.startsWith('data: '))continue;const e=JSON.parse(frame.slice(6));if(e.error)throw new Error(e.error);if(e.delta){answer+=e.delta;if(epoch===tutorEpoch){pending.classList.remove('thinking-message');pending.textContent=answer;$('tutor-messages').scrollTop=$('tutor-messages').scrollHeight;}}if(e.done){done=true;if(epoch===tutorEpoch&&e.questions)setQuick(e.questions);}}}if(!done)throw new Error('Поток прерван');const next=[...history,{role:'user',content:msg,quote},{role:'assistant',content:answer}].slice(-30);histories.set(key,next);if(epoch===tutorEpoch){TUTOR_HISTORY=next;formatMath(pending);refreshModelBadge();}}catch(e){if(epoch===tutorEpoch){pending.classList.add('tutor-error');pending.textContent=answer+(answer?'\n\n':'')+(e.name==='AbortError'?'Генерация остановлена.':e.message);
      if(!answer&&e.name!=='AbortError'){
        if(!$('tutor-input').value){$('tutor-input').value=msg;if(quote){selectedContext=quote;$('active-quote').replaceChildren(quoteBox(quote,true));$('active-quote').hidden=false;}}
        if(/недоступ|подключ|поток|fetch|network/i.test(e.message)){
          const action=document.createElement('button');action.type='button';action.className='btn gray tutor-error-action';action.textContent='Настройки ИИ';
          action.onclick=()=>window.showAISettings();pending.append(document.createElement('br'),action);
        }
      }}}finally{tutorBusy=false;pending.classList.remove('thinking-message');$('global-tutor').classList.remove('thinking');tutorAbort=null;$('tutor-send').textContent='Отправить';$('tutor-send').type='submit';$('tutor-send').onclick=null;}}
// One quote per message. UI sends only same-task local references, never pasted image bytes.
let selectionTimer, noticeTimer, pendingQuote=null;
function selectionProblem(text) {
  const box=$('selection-warning');
  box.textContent=text;box.hidden=false;
  clearTimeout(noticeTimer);
  noticeTimer=setTimeout(()=>{box.hidden=true;},3200);
}
function clearQuote(){
  selectedContext=null;
  $('active-quote').replaceChildren();$('active-quote').hidden=true;
}
function quoteBox(quote,interactive=false){
  const box=document.createElement('div');box.className='quote-body';
  const label=document.createElement('b');
  label.textContent=quote.qid?'Фрагмент · ID '+quote.qid:'Фрагмент диалога';box.append(label);
  if(quote.text){
    const text=document.createElement('span');text.textContent=quote.text;
    box.append(text);
  }
  if(quote.images.length){
    const strip=document.createElement('div');strip.className='quote-images';
    for(const src of quote.images){
      const image=document.createElement('img');image.src=src;image.alt='Выделенный рисунок';
      strip.append(image);
    }
    const count=document.createElement('small');count.textContent='Рисунков: '+quote.images.length;
    strip.append(count);box.append(strip);
  }
  if(interactive){
    const remove=document.createElement('button');remove.type='button';remove.textContent='×';
    remove.className='quote-remove';remove.setAttribute('aria-label','Убрать фрагмент');
    remove.onclick=()=>{clearQuote();$('tutor-input').focus();};box.append(remove);
  }
  return box;
}
function attachQuote(quote){
  if(!CURRENT||EXAM?.status==='active'||!quote)return;
  tutorOpen(quote.qid);
  if(quote.qid!==TUTOR_QID)return;
  selectedContext=quote;
  $('selection-warning').hidden=true;
  const box=$('active-quote');box.replaceChildren(quoteBox(quote,true));box.hidden=false;
  track('selection',quote.qid);
  if(!$('tutor-input').value.trim())$('tutor-input').value='Объясни выделенный фрагмент';
  $('tutor-input').focus();
}
function validateQuote(qid,text,images){
  text=text.trim();
  if(text.length>900||images.length>4)throw Error('Выберите до 900 символов и 4 рисунков из одного задания.');
  if(!text&&!images.length)return null;
  const card=qid?$('card-'+qid):null;
  const allowed=new Set(card?[...card.querySelectorAll('.task-text img,.task-images img,.solution-box img')].map(img=>img.src):[]);
  const urls=images.map(src=>{
    const url=new URL(src,location.href);
    if(url.origin!==location.origin||!url.pathname.startsWith('/files/')||!allowed.has(url.href))
      throw Error('Выберите рисунок из текущего задания.');
    return decodeURI(url.pathname);
  });
  return {qid:qid||null,text,images:urls};
}
function formulaAwareSelectionText(range,fallback,includeImages){
  const element=node=>node.nodeType===1?node:node.parentElement;
  const first=element(range.startContainer)?.closest('.katex');
  const last=element(range.endContainer)?.closest('.katex');
  const latex=node=>node?.querySelector('annotation[encoding="application/x-tex"]')?.textContent;
  const only=first&&first===last&&latex(first);
  if(only)return '\\('+only+'\\)';
  const piece=range.cloneContents();
  if(!includeImages&&!piece.querySelector('.katex'))return fallback;
  piece.querySelectorAll('.katex').forEach(el=>{
    const span=el.querySelector('.katex-html');
    el.replaceWith(latex(el)?' \\('+latex(el)+'\\) ':span?.textContent||el.textContent);
  });
  piece.querySelectorAll('img').forEach((img,i)=>img.replaceWith(' [рис. '+(i+1)+'] '));
  return piece.textContent.replace(/\s+/g,' ').replace(/\s+([.,;:])/g,'$1').trim();
}
function extractSelection(s){
  if(!s||s.rangeCount!==1||s.isCollapsed)return null;
  const range=s.getRangeAt(0);
  const el=node=>node.nodeType===1?node:node.parentElement;
  const a=el(range.startContainer),b=el(range.endContainer);
  if(!a||!b)return null;
  const first=a.closest('.task-card'),last=b.closest('.task-card');
  if((first||last)&&first!==last)throw Error('Можно выбрать фрагмент только одного задания.');
  const msg=a.closest('.tutor-message');
  if(!first){
    if(!msg||msg!==b.closest('.tutor-message')||msg.matches('.tutor-error,.thinking-message'))return null;
    return validateQuote(TUTOR_QID,s.toString(),[]);
  }
  const scope='.task-text,.task-images,.solution-box';
  if(!a.closest(scope)||!b.closest(scope))throw Error('Выделите фрагмент условия или решения внутри одного задания.');
  const images=[...first.querySelectorAll('.task-text img,.task-images img,.solution-box img')]
              .filter(img=>range.intersectsNode(img)).map(img=>img.src);
  const text=formulaAwareSelectionText(range,s.toString(),images.length>0);
  return validateQuote(first.id.slice(5),text,images);
}
document.addEventListener('selectionchange',()=>{
  clearTimeout(selectionTimer);
  selectionTimer=setTimeout(()=>{
    const button=$('ask-selection'),s=window.getSelection();
    button.hidden=true;pendingQuote=null;
    if(!CURRENT||EXAM?.status==='active'||!s||s.isCollapsed)return;
    try{pendingQuote=extractSelection(s);}catch(e){selectionProblem(e.message);return;}
    if(!pendingQuote)return;
    const rect=s.getRangeAt(0).getBoundingClientRect();
    button.style.left=Math.max(8,Math.min(innerWidth-175,rect.left))+'px';
    button.style.top=Math.max(8,Math.min(innerHeight-48,rect.top-45))+'px';button.hidden=false;
  },130);
});
$('ask-selection').addEventListener('mousedown',e=>e.preventDefault());
$('ask-selection').onclick=()=>{
  const quote=pendingQuote;
  $('ask-selection').hidden=true;
  window.getSelection()?.removeAllRanges();
  attachQuote(quote);
};
$('tasks-list').addEventListener('click',e=>{
  const img=e.target.closest('.task-text img,.task-images img,.solution-box img');
  if(!img||!window.getSelection()?.isCollapsed)return;
  const card=img.closest('.task-card');if(!card)return;
  try{attachQuote(validateQuote(card.id.slice(5),'',[img.src]));}
  catch(err){selectionProblem(err.message);}
});
document.addEventListener('copy',e=>{
  if(!e.clipboardData||!CURRENT)return;
  try{
    const quote=extractSelection(window.getSelection());
    if(!quote?.qid)return;
    const block=document.createElement('blockquote');block.dataset.ogeTask=quote.qid;
    block.textContent=quote.text;
    for(const src of quote.images){
      const img=document.createElement('img');img.src=new URL(src,location.href).href;block.append(img);
    }
    e.clipboardData.setData('text/plain',quote.text||'[Рисунок]');
    e.clipboardData.setData('text/html',block.outerHTML);e.preventDefault();
  }catch(err){
    if(window.getSelection()?.anchorNode?.parentElement?.closest('.task-card')){
      e.preventDefault();selectionProblem(err.message);
    }
  }
});
$('tutor-input').addEventListener('paste',e=>{
  const clipboard=e.clipboardData;
  if(!clipboard)return;
  const html=clipboard.getData('text/html');
  const containsFile=[...clipboard.items].some(it=>it.kind==='file');
  if(!html&&!containsFile)return;
  if(html.length>120000){e.preventDefault();selectionProblem('Скопируйте небольшой фрагмент одного задания.');return;}
  const t=document.createElement('template');t.innerHTML=html;
  const blocks=t.content.querySelectorAll('[data-oge-task]'),imgs=t.content.querySelectorAll('img');
  if(!blocks.length&&!imgs.length&&!containsFile)return;
  e.preventDefault();
  if(blocks.length>1||(!imgs.length&&containsFile)||!TUTOR_QID||
      (blocks.length&&blocks[0].dataset.ogeTask!==TUTOR_QID)){
    selectionProblem('Скопируйте фрагмент из одного текущего задания на сайте.');return;
  }
  try{
    const text=blocks.length?blocks[0].textContent:clipboard.getData('text/plain');
    attachQuote(validateQuote(TUTOR_QID,text,[...imgs].map(img=>img.getAttribute('src')||'')));
  }catch(err){selectionProblem(err.message);}
});
for(const ev of ['pointerdown','keydown','scroll','touchstart'])document.addEventListener(ev,()=>lastInput=Date.now(),{passive:true,capture:true});
setInterval(()=>{if(CURRENT&&!document.hidden&&Date.now()-lastInput<60000)track('heartbeat',null,30);},30000);setInterval(()=>{if(CURRENT&&!document.hidden)refreshModelBadge();},30000);
// Independent previews: generating a personal training never overwrites the ordinary card.
let ordinaryPreview=null,personalPreview=null,sourcePreview=null,variantGenerating=false,personalChoice=new Set(),personalMinutes='75';
function renderVariantHome(){
  if(EXAM?.status==='active')return;exitPractice();const box=$('variant-wrap');
  const available=new Set(TASKS.flatMap(t=>(t.zones||[t.zone]).map(z=>Number(String(z).split('.')[0]))).filter(n=>n>=6&&n<=25));const blocks=new Map();for(const t of TASKS){if(t.official_block&&!t.incomplete){const ns=blocks.get(t.official_block)||new Set();ns.add(Number(t.official_position));blocks.set(t.official_block,ns);}}if([...blocks.values()].some(ns=>[1,2,3,4,5].every(n=>ns.has(n))))for(let n=1;n<=5;n++)available.add(n);
  box.innerHTML=`<section class="variant-hero"><div><span class="eyebrow">МАТЕМАТИКА · ОГЭ</span><h2>Варианты и экзамены</h2><p>25 заданий · 3 ч 55 мин · до 31 балла</p></div><div class="hero-math" aria-hidden="true">√x</div></section>
  <div class="variant-switch" role="group" aria-label="Разделы вариантов">
  ${['Полный вариант','Из ФИПИ','По темам','История'].map((name,i)=>`<button type="button" aria-pressed="${i===0}" ${i===1?'hidden':''} onclick="chooseBuilder(${i})">${name}</button>`).join('')}</div>
  <section class="card v2-card variant-builder"><div class="builder-heading"><span class="mode-icon">↻</span><div><h3>Открыть вариант</h3><p>Введи номер, чтобы вернуться к тем же заданиям, или выбери случайный вариант.</p></div></div><div class="variant-seed-row"><label class="variant-field">Номер варианта<input id="variant-seed" maxlength="64" placeholder="Например, 482916" value="${esc(ordinaryPreview?.code||'')}"></label><button class="btn" data-variant-action onclick="generateVariant()">Открыть</button><button class="btn gray" data-variant-action onclick="generateVariant(true)">Случайный вариант</button></div><div class="variant-notice">В тренировке можно смотреть решения. На экзамене ИИ проверит задания № 20–25 после сдачи работы.</div><p id="variant-error" class="variant-error" role="status" hidden></p><div id="variant-info"></div></section>
  <section class="card v2-card variant-builder" id="source-variant-card" hidden><div class="builder-heading"><span class="mode-icon" aria-hidden="true">▤</span><div><h3>Вариант ФИПИ</h3><p>Все 25 заданий одного документа, в исходном порядке и без примеси других задач.</p></div></div><div class="variant-seed-row"><label class="variant-field">Документ<select id="source-variant-doc"></select></label><button class="btn" type="button" id="source-variant-open" data-variant-action>Открыть вариант</button></div><p id="source-variant-error" class="variant-error" role="status" hidden></p><div id="source-variant-info"></div></section>
  <section class="card v2-card variant-builder"><div class="builder-heading"><span class="mode-icon personal-mode">✦</span><div><h3>Тренировка по темам</h3><p>Подбери тренировку по статистике или выбери темы вручную.</p></div></div><div class="personal-settings"><div><span class="builder-label">Время подготовки</span><div class="duration-switch" role="group" aria-label="Время подготовки">${['60','75','90'].map(m=>`<button type="button" class="duration-option ${personalMinutes===m?'selected':''}" aria-pressed="${personalMinutes===m}" onclick="chooseDuration('${m}')">${m} мин</button>`).join('')}</div></div><button class="btn" data-variant-action onclick="generatePersonal(false)">✦ Подобрать по слабым темам</button></div><div class="topic-divider"></div><div class="topic-heading"><div><b>Или выбери номера заданий</b><p>Задания № 1–5 всегда идут одним блоком.</p></div><button class="btn gray small-btn" type="button" onclick="clearPersonalTopics()">Сбросить</button></div><div class="v8-topic-grid" role="group" aria-label="Темы тренировок">${Array.from({length:25},(_,i)=>i+1).map(n=>`<button type="button" class="topic-chip ${personalChoice.has(n)?'selected':''}" data-topic="${n}" aria-pressed="${personalChoice.has(n)}" ${available.has(n)?'':'disabled title="Пока нет полного блока или задач"'} onclick="togglePersonalTopic(${n})"><span>${n}</span><span class="topic-tick" aria-hidden="true">✓</span></button>`).join('')}</div><div class="personal-actions"><span id="personal-count" class="builder-label">Выбрано тем: ${personalChoice.size}</span><button class="btn" data-variant-action id="personal-custom" onclick="generatePersonal(true)" ${personalChoice.size?'':'disabled'}>Создать по выбранным темам</button></div><p id="personal-error" class="variant-error" role="status" hidden></p><div id="personal-info"></div></section>
  <section class="card v2-card variant-builder"><div class="builder-heading"><span class="mode-icon exam-mode">◷</span><div><h3>История экзаменов</h3><p>Результаты и разбор завершённых попыток.</p></div></div><div id="exam-history" class="exam-history">Загрузка…</div></section>`;
  chooseBuilder(0);
  if(ordinaryPreview)showVariantInfo(ordinaryPreview);if(personalPreview)showVariantInfo(personalPreview);
  const sourceCard=$('source-variant-card');
  api2('/api/v2/variant-sources').then(items=>{
    if(!sourceCard.isConnected||!items.length)return;
    $('source-variant-doc').replaceChildren(...items.map(d=>new Option(d.label,d.sha256)));
    document.querySelectorAll('.variant-switch button')[1].hidden=false;
    if(sourcePreview){
      $('source-variant-doc').value=sourcePreview.source.sha256;
      if($('source-variant-doc').value)showVariantInfo(sourcePreview);
    }
    $('source-variant-open').onclick=()=>openSourceVariant($('source-variant-doc').value);
  }).catch(()=>{});

  $('variant-seed').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();generateVariant();}});
  api2('/api/v2/exam/history').then(xs=>{xs=xs.filter(x=>!x.code.startsWith('IT-'));const el=$('exam-history');if(!el)return;el.replaceChildren(...xs.map(x=>{const b=document.createElement('button');b.className='history-item';b.textContent='№ '+x.code+' · '+new Date(x.started*1000).toLocaleDateString();b.onclick=()=>openExam(x.id);return b;}));if(!xs.length)el.textContent='Пока нет завершённых экзаменов.';}).catch(e=>{if($('exam-history'))$('exam-history').textContent=e.message;});
}
function chooseDuration(m){personalMinutes=m;document.querySelectorAll('.duration-option').forEach(b=>{const active=b.textContent.trim()===m+' мин';b.classList.toggle('selected',active);b.setAttribute('aria-pressed',String(active));});}
function togglePersonalTopic(n){if(personalChoice.has(n))personalChoice.delete(n);else personalChoice.add(n);syncPersonalTopics();}
function clearPersonalTopics(){personalChoice.clear();syncPersonalTopics();}
function syncPersonalTopics(){document.querySelectorAll('.topic-chip').forEach(b=>{const active=personalChoice.has(Number(b.dataset.topic));b.classList.toggle('selected',active);b.setAttribute('aria-pressed',String(active));});if($('personal-count'))$('personal-count').textContent='Выбрано тем: '+personalChoice.size;if($('personal-custom'))$('personal-custom').disabled=variantGenerating||!personalChoice.size;}
function variantError(id,message){const el=$(id);if(el){el.hidden=!message;el.textContent=message||'';}}
function setVariantBusy(busy){variantGenerating=busy;document.querySelectorAll('[data-variant-action]').forEach(b=>b.disabled=busy);syncPersonalTopics();}
async function generateVariant(random=false){if(variantGenerating)return;variantError('variant-error','');setVariantBusy(true);try{const seed=random?'':$('variant-seed').value.trim();const v=seed.startsWith('P-')?await api2('/api/v2/variants/'+encodeURIComponent(seed)):await api2('/api/v2/variants',{seed});if(v.personal){chooseBuilder(2);personalPreview=v;showVariantInfo(v);$('personal-info')?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'nearest'});}else if(v.source){
    sourcePreview=v;const src=$('source-variant-card'),doc=$('source-variant-doc');
    if(src&&doc){if(![...doc.options].some(o=>o.value===v.source.sha256))doc.add(new Option(v.source.label,v.source.sha256));
      doc.value=v.source.sha256;chooseBuilder(1);showVariantInfo(v);src.scrollIntoView({block:'nearest'});}
  }else{ordinaryPreview=v;showVariantInfo(v);if($('variant-seed'))$('variant-seed').value=v.code;}}catch(e){variantError('variant-error',e.message);}finally{setVariantBusy(false);}}
async function openSourceVariant(sha){
  if(variantGenerating||!sha)return;
  variantError('source-variant-error','');setVariantBusy(true);
  try{
    sourcePreview=await api2('/api/v2/variant-sources/'+encodeURIComponent(sha),{});
    showVariantInfo(sourcePreview);
  }catch(e){variantError('source-variant-error',e.message);}finally{setVariantBusy(false);}
}
function taskNumber(t,i){return t.official_position||String(t.zone||'').split('.')[0]||i+1;}
async function generatePersonal(custom){if(variantGenerating)return;variantError('personal-error','');const topics=custom?[...personalChoice].sort((a,b)=>a-b):[];if(custom&&!topics.length){variantError('personal-error','Выбери хотя бы одну тему.');return;}setVariantBusy(true);try{personalPreview=await api2('/api/v2/variants',{personal:true,topics,minutes:Number(personalMinutes)});showVariantInfo(personalPreview);$('personal-info')?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'nearest'});}catch(e){variantError('personal-error',e.message);}finally{setVariantBusy(false);}}
function showVariantInfo(v){const el=$(v.personal?'personal-info':v.source?'source-variant-info':'variant-info');if(!el)return;const counts=new Map();v.tasks.forEach((t,i)=>{const n=taskNumber(t,i);counts.set(String(n),(counts.get(String(n))||0)+1);});const groups=[...counts].sort((a,b)=>Number(a[0])-Number(b[0]));const estimated=groups.reduce((sum,[n,count])=>sum+count*(Number(n)<=19?4:12),0);el.innerHTML=`<div class="variant-preview v8-preview"><div class="preview-heading"><div><span class="eyebrow">${v.personal?'ПЕРСОНАЛЬНАЯ ТРЕНИРОВКА':v.source?'ВАРИАНТ ИЗ ИСТОЧНИКА':'ВАРИАНТ ГОТОВ'}</span><h3>№ ${esc(v.code)}</h3><p>${v.tasks.length} заданий · ${v.personal?`≈ ${estimated} мин · ${groups.length} тем`:v.complete?'полный вариант':'тренировка по доступным заданиям'}</p></div><button type="button" class="btn gray small-btn" data-copy-variant>Копировать номер</button></div>${v.personal?`<div class="preview-topics">${groups.map(([n,count])=>`<span><b>№${esc(n)}</b><small>${count} шт.</small></span>`).join('')}</div>`:`<div class="preview-numbers">${v.tasks.map((t,i)=>`<span>${esc(taskNumber(t,i))}</span>`).join('')}</div>`}<div class="v2-actions"><button class="btn" data-start-practice>Начать тренировку →</button>${v.complete?'<button class="btn green" data-start-exam>Начать экзамен</button>':''}</div></div>`;el.querySelector('[data-start-practice]').onclick=()=>{VARIANT=v;practiceVariant();};const exam=el.querySelector('[data-start-exam]');if(exam)exam.onclick=()=>{VARIANT=v;startExam();};const copy=el.querySelector('[data-copy-variant]');copy.onclick=async()=>{try{await navigator.clipboard.writeText(v.code);copy.textContent='Скопировано';}catch{copy.textContent=v.code;}};}

let practiceMode=false;
function markPractice(qid,status){if(!practiceMode||!VARIANT)return;const i=VARIANT.tasks.findIndex(t=>t.qid===qid),el=$('practice-nav').querySelector(`[data-index="${i}"]`);if(!el)return;el.dataset.result=status;el.setAttribute('aria-label',`Задание ${i+1}: ${status==='correct'?'верно':status==='incorrect'?'неверно':'ожидает проверки'}`);}
async function refreshPracticeMarks(){if(!practiceMode||!VARIANT)return;const code=VARIANT.code;try{const marks=await api2('/api/v2/variants/'+encodeURIComponent(code)+'/marks');if(!practiceMode||VARIANT?.code!==code)return;for(const [qid,status] of Object.entries(marks))markPractice(qid,status);}catch(e){console.error(e);}}

function exitPractice(reset=true){if(!practiceMode)return;practiceMode=false;document.body.classList.remove('practice-mode');$('practice-nav').hidden=true;if(reset)resetContent();}
function practiceVariant(){if(!loaded||!VARIANT)return;toggleCatalog(false);selectedZone=null;showTab('tasks',document.querySelector('.nav-tab'));practiceMode=true;document.body.classList.add('practice-mode');$('current-title').textContent='Тренировка · вариант № '+VARIANT.code;$('zone-stats').textContent=VARIANT.tasks.length+' заданий · решения и ИИ доступны';const nav=$('practice-nav');nav.hidden=false;nav.innerHTML=`<button class="btn gray" onclick="exitPractice();showTab('variants',$('variants-tab'))">← К вариантам</button><div class="practice-numbers">${VARIANT.tasks.map((t,i)=>`<button class="jump-task" data-index="${i}" title="${VARIANT.personal?'Задание '+(i+1)+' · тема №'+esc(taskNumber(t,i)):'Задание №'+esc(taskNumber(t,i))}">${VARIANT.personal?i+1:esc(taskNumber(t,i))}</button>`).join('')}</div>`;renderTasks(VARIANT.tasks);nav.querySelectorAll('.jump-task').forEach((b,i)=>b.onclick=()=>$('card-'+VARIANT.tasks[i].qid)?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'}));$('tasks-list').scrollTop=0;refreshPracticeMarks();}
async function startExam(){if(!VARIANT||!await examDialog())return;try{examIndex=0;exitPractice();showTab('variants',$('variants-tab'));EXAM=await api2('/api/v2/exam/start',{code:VARIANT.code});examOffset=EXAM.server_now*1000-Date.now();tutorClose();renderExam();}catch(e){notifyStudent(e.message);}}
async function openExam(id){try{EXAM=await api2('/api/v2/exam/'+id);examOffset=EXAM.server_now*1000-Date.now();if(EXAM.status!=='active')EXAM=await api2('/api/v2/exam/'+id+'/finish',{});renderExam();}catch(e){notifyStudent(e.message);}}
let examSaveQueue=Promise.resolve(),examIndex=0,examOffset=0;
async function examGo(i){try{await saveExamInput();examIndex=i;renderExam();}catch(e){notifyStudent('Ответ не сохранён: '+e.message);}}
function examLock(on){$('global-tutor').hidden=on||!CURRENT;document.body.classList.toggle('exam-mode-active',on);document.querySelectorAll('.nav-tab').forEach(b=>{b.disabled=on&&b.id!=='variants-tab';});if(on){tutorAbort?.abort();$('tasks-list').replaceChildren();$('progress-wrap').replaceChildren();tutorClose();$('tutor-messages').replaceChildren();histories.clear();TUTOR_HISTORY=[];}}
function renderExam(){clearInterval(examTimer);const box=$('variant-wrap');if(!EXAM)return renderVariantHome();const active=EXAM.status==='active';examLock(active);if(!active){renderExamResult();return;}box.scrollTop=0;examIndex=Math.min(examIndex,EXAM.tasks.length-1);const t=EXAM.tasks[examIndex],a=EXAM.answers.find(x=>x.qid===t.qid);box.innerHTML=`<section class="exam-banner"><div><span class="eyebrow">ЭКЗАМЕН · МАТЕМАТИКА</span><h2>Вариант № ${esc(EXAM.code)}</h2><p>🔒 ИИ и решения заблокированы</p></div><div class="exam-timer"><span>ОСТАЛОСЬ</span><b id="exam-clock"></b></div></section><div class="card v2-card exam-navigation"><p>Задание ${examIndex+1} из ${EXAM.tasks.length} · сохранено ${EXAM.answers.filter(x=>x.answer?.trim()).length}</p><div class="v2-numbers">${EXAM.tasks.map((x,i)=>`<button class="btn ${i===examIndex?'':'gray'} ${EXAM.answers.some(y=>y.qid===x.qid&&y.answer)?'answered':''}" onclick="examGo(${i})">${i+1}</button>`).join('')}</div></div><div class="card v2-card exam-task"><span class="eyebrow">${examIndex<19?"ЧАСТЬ 1 · КРАТКИЙ ОТВЕТ":"ЧАСТЬ 2 · РАЗВЁРНУТОЕ РЕШЕНИЕ"}</span><h3>Задание № ${taskNumber(t,examIndex)}</h3><div class="task-text task-html">${taskBody(t)}</div>${taskOptions(t)}${examIndex<19?`<input id="exam-answer" maxlength="500" placeholder="${t.answer_format==='roots'?'Корни через ;':'Краткий ответ'}" value="${esc(a?.answer||'')}">`:`<textarea id="exam-answer" maxlength="6000" placeholder="Запиши ход решения. ИИ проверит его после сдачи работы.">${esc(a?.answer||'')}</textarea>`}<div class="v2-actions"><button class="btn gray" ${examIndex===0?"disabled":""} onclick="examGo(${Math.max(0,examIndex-1)})">Назад</button><button class="btn" ${examIndex===EXAM.tasks.length-1?"disabled":""} onclick="examGo(${Math.min(EXAM.tasks.length-1,examIndex+1)})">Далее</button><button class="btn green" id="save-current">Сохранить</button><span id="save-note" role="status">${a?.answer?'Ответ сохранён':''}</span><button class="btn red" onclick="finishExam()">Завершить экзамен</button></div></div>`;
  bindExamInput();const tick=()=>{const remain=Math.max(0,Math.ceil((EXAM.deadline*1000-Date.now()-examOffset)/1000));$('exam-clock').textContent=[Math.floor(remain/3600),Math.floor(remain/60)%60,remain%60].map(n=>String(n).padStart(2,'0')).join(':');if(!remain){clearInterval(examTimer);finishExam(true);}};tick();examTimer=setInterval(tick,1000);
}
function taskBody(t){return (t.url?.includes('sdamgia.ru/')?'<small class="exam-credit">Источник · Решу ОГЭ</small>':'')+(t.html_display||esc(t.text)+(t.local_images_url||[]).map(src=>`<img src="${esc(src)}" alt="Рисунок задания">`).join(''));}
function renderExamResult(){const box=$('variant-wrap');box.scrollTop=0;const answered=EXAM.answers.filter(a=>a.answer?.trim()).length;box.innerHTML=`<section class="exam-banner finished"><div><span class="eyebrow">ЭКЗАМЕН ЗАВЕРШЁН</span><h2>Вариант № ${esc(EXAM.code)}</h2><p>Посмотри решения и разбери ошибки.</p></div><div class="exam-timer"><span>БАЛЛЫ</span><b>${EXAM.points} / ${EXAM.tasks.length===25?31:EXAM.tasks.length}</b></div></section><div class="card v2-card result-summary"><div><span>Ответов</span><b>${answered} / ${EXAM.tasks.length}</b></div><div><span>Ожидают проверки</span><b>${EXAM.pending}</b></div><button class="btn gray" onclick="leaveExam()">← К вариантам</button></div><div class="v2-results">${EXAM.tasks.map((t,i)=>{const a=EXAM.answers.find(x=>x.qid===t.qid)||{}, status=a.status==='pending'?'pending':a.points>0?'correct':a.answer?'incorrect':'empty';return `<article class="card v2-card result-row ${status}"><div class="result-heading"><span class="result-number">${i+1}</span><div><h3>Задание №${i+1}</h3><p>${a.answer?'Ответ: '+esc(a.answer):'Ответ отсутствует'}${a.comment&&(a.answer||a.comment!=='Ответ отсутствует')?' · '+esc(a.comment):''}</p></div><span class="result-points">${a.points??'—'} / ${i<19?1:2}</span></div><details class="result-condition"><summary>Посмотреть условие</summary><div class="task-html task-text">${taskBody(t)}</div>${taskOptions(t)}</details><div class="v2-actions"><button class="btn gray" onclick="examSolution('${t.qid}',this)">${t.answer_only?'Показать ответ':'Показать решение'}</button><button class="btn" onclick="aiSolveTask('${t.qid}')">✦ Разбор ИИ</button>${a.status==='pending'&&!EXAM.grading?`<button class="btn green" onclick="checkExam('${t.qid}',this)">Повторить проверку</button>`:''}</div><div class="exam-solution" hidden></div></article>`;}).join('')}</div>`;followScore();}
function taskOptions(t){return (t.html_display||'').includes('oge-answer-options')?'':(t.options||[]).map(o=>`<p>${esc(o.text)}</p>`).join('');}
async function examSolution(qid,b){const d=b.closest('.result-row').querySelector('.exam-solution'), noun=EXAM?.tasks.find(t=>t.qid===qid)?.answer_only?'ответ':'решение';if(!d.hidden){d.hidden=true;b.textContent='Показать '+noun;return;}if(d.dataset.loaded){d.hidden=false;b.textContent='Скрыть '+noun;return;}b.disabled=true;try{const r=await api2('/api/v2/task/'+encodeURIComponent(qid)+'/solution');if(r.prototype){const w=document.createElement('b');w.textContent='Внимание: решение прототипа.';d.append(w);}const text=document.createElement('div');if(r.html)text.innerHTML=r.solution;else text.textContent=r.solution;d.append(text);d.dataset.loaded='1';d.hidden=false;b.textContent='Скрыть '+noun;}catch(e){notifyStudent(e.message);}finally{b.disabled=false;}}
async function checkExam(qid,b){b.disabled=true;try{EXAM=await api2('/api/v2/exam/'+EXAM.id+'/check/'+qid,{});renderExamResult();}catch(e){notifyStudent(e.message);b.disabled=false;}}
function leaveExam(){clearTimeout(scoreTimer);EXAM=null;examIndex=0;renderVariantHome();$('variant-wrap').scrollTop=0;}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&CURRENT)api2('/api/v2/session').then(s=>{if(s.role!=='student'||s.id!==CURRENT.id)location.reload();}).catch(()=>{});});
initV2();
