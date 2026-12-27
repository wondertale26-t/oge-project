function visibleInput(s){return /[^\s\p{C}\p{M}\p{Z}]/u.test(s||'')}
function notifyStudent(text){
  let el=document.querySelector('#student-note');
  if(!el){el=document.createElement('div');el.id='student-note';el.setAttribute('role','status');document.body.append(el)}
  el.textContent=text;el.hidden=false;clearTimeout(el.timer);el.timer=setTimeout(()=>el.hidden=true,4200)
}
function examDialog(finishing=false){
  if(document.querySelector('#exam-dialog'))return Promise.resolve(false);
  const d=document.createElement('dialog');d.id='exam-dialog';d.setAttribute('aria-labelledby','exam-dialog-title');
  const count=finishing?EXAM.answers.filter(a=>visibleInput(a.answer)).length:0;
  const total=finishing?EXAM.tasks.length:VARIANT.tasks.length;
  d.innerHTML=`<div class="eyebrow">МАТЕМАТИКА · ОГЭ</div>
    <h2 id="exam-dialog-title">${finishing?'Завершить экзамен?':'Начать экзамен?'}</h2>
    <div class="exam-facts">${finishing?'Сохранено ответов: '+count+' из '+total:'25 заданий · 3 ч 55 мин · 31 балл'}</div>
    <p>${finishing?(count<total?'За пропущенные задания ты получишь 0 баллов. ':'')+'Изменить ответы после завершения нельзя.':'Время начнёт отсчитываться сразу. Ответы сохраняются автоматически. Решения и помощник будут доступны после завершения.'}</p>
    <p>ИИ проверит записанные решения № 20–25 после сдачи работы.</p>
    <form method="dialog"><button class="btn gray" value="cancel" autofocus>${finishing?'Продолжить работу':'Отмена'}</button>
    <button class="btn ${finishing?'red':'green'}" value="yes">${finishing?'Сдать работу':'Начать экзамен'}</button></form>`;
  document.body.append(d);
  return new Promise(resolve=>{d.onclose=()=>{d.remove();resolve(d.returnValue==='yes')};d.showModal()})
}
let examSavingTimer,endingExam=false;
async function saveExamInput(){
  clearTimeout(examSavingTimer);
  const input=$('exam-answer'),exam=EXAM;
  if(!input||exam?.status!=='active')return;
  const qid=exam.tasks[examIndex].qid,answer=visibleInput(input.value)?input.value:'';
  const save=async()=>{
    const old=exam.answers.find(a=>a.qid===qid)?.answer||'';
    if(answer!==old){
      const path='/api/v2/exam/'+exam.id+'/answer';
      if(answer)await api2(path,{qid,answer});
      else await api2(path+'/'+encodeURIComponent(qid),undefined,'DELETE');
      exam.answers=exam.answers.filter(a=>a.qid!==qid);
      if(answer)exam.answers.push({qid,answer})
    }
    if(input===$('exam-answer')&&EXAM===exam){
      $('save-note').textContent=answer?'Ответ сохранён':'Нет ответа';
      const nav=document.querySelector('.exam-navigation');
      nav.querySelector('p').textContent='Задание '+(examIndex+1)+' из '+exam.tasks.length+' · сохранено '+exam.answers.length;
      nav.querySelectorAll('.v2-numbers button')[examIndex].classList.toggle('answered',!!answer)
    }
  };
  examSaveQueue=examSaveQueue.catch(()=>{}).then(save);return examSaveQueue
}
function bindExamInput(){
  const input=$('exam-answer'),button=$('save-current');
  const update=()=>{button.disabled=!visibleInput(input.value)};
  update();input.oninput=()=>{
    update();$('save-note').textContent='Сохранение…';
    clearTimeout(examSavingTimer);examSavingTimer=setTimeout(()=>saveExamInput().catch(e=>notifyStudent(e.message)),550)
  };
  button.onclick=async()=>{try{await saveExamInput();notifyStudent('Ответ сохранён')}catch(e){notifyStudent(e.message)}};
}
async function finishExam(expired=false){
  if(expired)document.querySelector('#exam-dialog')?.close('cancel');
  if(endingExam||EXAM?.status!=='active')return;
  try{
    if(!expired){await saveExamInput();if(!await examDialog(true))return}
    if(endingExam||EXAM?.status!=='active')return;
    endingExam=true;clearTimeout(examSavingTimer);
    EXAM=await api2('/api/v2/exam/'+EXAM.id+'/finish',{});
    renderExam();if(!loaded){await loadCatalogue();loadHomework()}
  }catch(e){notifyStudent(e.message)}
  finally{endingExam=false}
}
let scoreTimer;
function followScore(){
  clearTimeout(scoreTimer);
  if(!EXAM?.grading)return;
  const previous=EXAM,box=$('variant-wrap');
  const note=document.createElement('p');note.className='grading-note';note.setAttribute('role','status');note.textContent='ИИ проверяет развёрнутые решения. Баллы обновятся автоматически.';
  box.querySelector('.result-summary').after(note);
  scoreTimer=setTimeout(async()=>{
    if(EXAM!==previous)return;
    try{
      const data=await api2('/api/v2/exam/'+previous.id);
      if(EXAM!==previous)return;
      if(data.grading&&data.pending===previous.pending){note.remove();followScore();return}
      const top=box.scrollTop;
      const saved=[...box.querySelectorAll('.result-row')].map(r=>[r.querySelector('details').open,r.querySelector('.exam-solution')]);
      EXAM=data;renderExamResult();
      box.querySelectorAll('.result-row').forEach((row,i)=>{
        row.querySelector('details').open=saved[i][0];
        if(saved[i][1].dataset.loaded){row.querySelector('.exam-solution').replaceWith(saved[i][1]);if(!saved[i][1].hidden)row.querySelector('.v2-actions button').textContent='Скрыть решение'}
      });box.scrollTop=top
    }catch(e){note.textContent='Не удалось обновить баллы. Открой работу из истории ещё раз.'}
  },2500)
}
function chooseBuilder(index){
  const sections=document.querySelectorAll('#variant-wrap > .variant-builder');
  sections.forEach((s,i)=>s.hidden=i!==index);
  document.querySelectorAll('.variant-switch button').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)))
}
