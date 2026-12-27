/* Review actual stored attempts. Opening, checking and grading are separate actions. */
(() => {
  'use strict';
  const T=window.ogeTeacher,{$,esc,fmt,empty,feedback,loading,api,action,fmtDate,showDialog,currentDialog}=T;
  const P='/api/v2/teacher/';
  let loadRev=0,pendOffset=12,examOffset=12;

  async function loadReview(){
    const w=++loadRev;
    const pend=$('teacher-pending'),ex=$('teacher-exams');
    pend.innerHTML=loading();ex.innerHTML=loading();$('review-count').textContent='';
    const [p,r]=await Promise.allSettled([api(P+'pending'),api(P+'exams')]);
    if(w!==loadRev)return;
    if(p.status==='fulfilled'){
      $('review-count').textContent=fmt(p.value.length)+(p.value.length>=100?'+':'');
      drawPending(pend,p.value);
    }else pend.innerHTML=empty('Не удалось загрузить очередь',p.reason.message);
    if(r.status==='fulfilled')drawExams(ex,r.value);
    else ex.innerHTML=empty('Не удалось загрузить экзамены',r.reason.message);
  }
  function drawPending(dst,rows){
    if(!rows.length){dst.innerHTML=empty('Очередь пуста','Ответы, которые нельзя оценить автоматически, появятся здесь.');return;}
    dst.innerHTML=`<ul class="t-rowlist">${rows.slice(0,pendOffset).map(r=>`<li><div class="t-pair"><div><b>${esc(T.name(r))}</b>
      <small>Класс ${esc(r.cls)} · ID ${esc(r.qid)}</small></div>
      <button type="button" class="t-button t-subtle t-small" data-pending="${r.id}">Проверить ответ</button></div></li>`).join('')}</ul>
    ${rows.length>pendOffset?'<button type="button" class="t-button t-subtle t-small" id="more-pending">Ещё ответы</button>':''}`;
    dst.querySelectorAll('[data-pending]').forEach(b=>b.onclick=()=>reviewPending(rows.find(r=>r.id===Number(b.dataset.pending))));
    if($('more-pending'))$('more-pending').onclick=()=>{pendOffset+=12;drawPending(dst,rows);};
  }
  async function reviewPending(row){
    const {body,token}=showDialog('Учебный ответ · '+T.name(row),loading('Открываем фактическое условие…'));
    let t=null,msg='';
    try{t=await api(P+'task/'+encodeURIComponent(row.qid));}
    catch(e){msg=e.message;}
    if(!currentDialog(token))return;
    body.innerHTML=`<div class="t-stack"><p>Класс ${esc(row.cls)} · ID ${esc(row.qid)}</p>
      ${t?T.taskHTML(t,true):empty('Условие не открыто',msg)}
      <div><h3>Ответ ученика</h3><pre class="t-task-answer">${esc(row.user_answer||'—')}</pre></div>
      <div class="t-actions"><button type="button" class="t-button t-primary" data-grade="correct" ${t?'':'disabled'}>Отметить верным</button>
        <button type="button" class="t-button t-subtle" data-grade="incorrect" ${t?'':'disabled'}>Отметить неверным</button></div>
      <p id="grade-result" class="t-feedback" role="status" hidden></p></div>`;
    body.querySelectorAll('.t-task-body').forEach(el=>window.typesetTaskMath?.(el));
    body.querySelectorAll('[data-grade]').forEach(b=>b.onclick=async()=>{
      const buttons=[...body.querySelectorAll('[data-grade]')];buttons.forEach(x=>x.disabled=true);
      try{
        await action(P+'pending/'+row.id,{status:b.dataset.grade});
        if(currentDialog(token))$('teacher-dialog').close();
        loadReview();
      }catch(e){if(currentDialog(token)){feedback($('grade-result'),e.message,'error');buttons.forEach(x=>x.disabled=false);}}
    });
  }
  function drawExams(dst,rows){
    if(!rows.length){dst.innerHTML=empty('Завершённых экзаменов нет','Тренировочные варианты проверяются в заданиях, экзамены появятся после сдачи полного комплекта.');return;}
    dst.innerHTML=`<ul class="t-rowlist">${rows.slice(0,examOffset).map(r=>`<li><div class="t-pair"><div>
      <b>${esc(T.name(r))}</b><small>${esc(r.cls)} · Вариант № ${esc(r.code)}</small></div>
      <button type="button" class="t-button t-subtle t-small" data-exam="${r.id}">Открыть экзамен</button></div></li>`).join('')}</ul>
      ${rows.length>examOffset?'<button type="button" class="t-button t-subtle t-small" id="more-teacher-exams">Ещё экзамены</button>':''}`;
    dst.querySelectorAll('[data-exam]').forEach(b=>b.onclick=()=>examDetails(Number(b.dataset.exam)));
    if($('more-teacher-exams'))$('more-teacher-exams').onclick=()=>{examOffset+=12;drawExams(dst,rows);};
  }
  async function examDetails(id,{opened=null,onlyPending=null,saved=null,qid=null,back=null}={}){
    const {body,token}=showDialog('Экзамен',loading('Загружаем ответы экзамена…'));
    try{
      const data=await api(P+'exams/'+id);
      if(!currentDialog(token))return;
      const answers=new Map(data.answers.map(a=>[a.qid,a]));
      const pending=data.tasks.flatMap((t,i)=>answers.get(t.qid)?.points==null?[i]:[]);
      const maxTotal=Math.min(data.tasks.length,19)+Math.max(0,data.tasks.length-19)*2;
      if(qid!=null)opened=data.tasks.findIndex(t=>t.qid===qid);
      let waitOnly=!!pending.length&&(onlyPending??(qid==null));
      if(waitOnly&&opened!=null&&!pending.includes(opened))opened=null;
      $('teacher-dialog-title').textContent='Экзамен · № '+data.code;
      body.innerHTML=`<div class="t-stack"><div class="t-pair"><b>${fmt(data.points)} ${T.plural(data.points,'балл','балла','баллов')} из ${maxTotal}</b>
       <span class="t-pill">Ожидает проверки: ${fmt(pending.length)}</span></div>
       <div class="t-exam-mode" role="group" aria-label="Показ заданий">
         <button type="button" class="t-button t-subtle t-small" data-exam-filter="all">Все задания</button>
         <button type="button" class="t-button t-subtle t-small" data-exam-filter="pending" ${pending.length?'':'disabled'}>Без оценки · ${fmt(pending.length)}</button>
         <button type="button" class="t-button t-subtle t-small" data-next-exam ${pending.length?'':'disabled'}>К следующему без оценки</button>
         ${back?'<button type="button" class="t-button t-subtle t-small" data-back-profile>К профилю</button>':''}
       </div>
       ${saved!=null?`<p class="t-feedback" role="status" data-kind="ok">Оценка за задание №${saved+1} сохранена.</p>`:''}
       ${data.tasks.map((t,i)=>{
         const a=answers.get(t.qid)||{},max=i<19?1:2,needsGrade=a.points==null;
         return `<details class="t-task-preview" data-exam-q="${i}" data-pending-grade="${needsGrade}" ${i===opened?'open':''}>
           <summary><b>Задание №${esc(t.official_position||i+1)}</b> · ${needsGrade?'Нет оценки':fmt(a.points)+' / '+max}</summary>
           <div class="t-task-body">${t.html_display||esc(t.text||'')}</div>
           <div class="t-stack"><h3>Ответ ученика</h3><pre class="t-task-answer">${esc(a.answer||'Ответ отсутствует')}</pre>
             ${needsGrade&&a.comment?`<p>${esc(a.comment)}</p>`:''}</div>
           <details class="t-disclosure" data-exam-reference="${i}"><summary>Эталон и решение</summary><div role="status"></div></details>
           <form class="t-stack" data-exam-form="${i}">
             <div class="t-split"><label class="t-field">Баллы<select name="points" required>
               ${needsGrade?'<option value="" selected disabled>Выберите баллы</option>':''}
               ${Array.from({length:max+1},(_,x)=>`<option value="${x}" ${a.points===x?'selected':''}>${x} из ${max}</option>`).join('')}</select></label>
             <label class="t-field">Комментарий<input name="comment" value="${esc(needsGrade?'':a.comment||'')}" maxlength="1000"></label></div>
             <button type="submit" class="t-button t-subtle t-small">Сохранить оценку</button>
             <p class="t-feedback" data-exam-status role="status" hidden></p>
           </form>
         </details>`;
       }).join('')}</div>`;
      const list=[...body.querySelectorAll('[data-exam-q]')];
      const choices=[...body.querySelectorAll('[data-exam-filter]')];
      let cursor=opened??-1;
      function filter(){
        for(const b of choices)b.setAttribute('aria-pressed',String((b.dataset.examFilter==='pending')===waitOnly));
        for(const row of list)row.hidden=waitOnly&&row.dataset.pendingGrade!=='true';
      }
      function focusTask(i){
        const row=list[i];
        if(!row||row.hidden)return;
        row.open=true;cursor=i;
        const summary=row.querySelector('summary');
        summary.focus({preventScroll:true});summary.scrollIntoView({block:'nearest'});
      }
      filter();
      choices.forEach(b=>b.onclick=()=>{waitOnly=b.dataset.examFilter==='pending';filter();});
      body.querySelector('[data-next-exam]').onclick=()=>{
        // Repeated clicks cycle only through tasks still waiting for a grade.
        if(pending.length)focusTask(pending.find(i=>i>cursor)??pending[0]);
      };
      if(back)body.querySelector('[data-back-profile]').onclick=back;
      list.forEach(row=>{
        const render=()=>{
          if(!row.open)return;
          if(!row.dataset.math){
            window.typesetTaskMath?.(row.querySelector(':scope > .t-task-body'));
            row.dataset.math='1';
          }
        };
        row.addEventListener('toggle',render);
        row.querySelector('summary').addEventListener('click',()=>{cursor=Number(row.dataset.examQ);});
        render();
      });
      if(opened!=null)focusTask(opened);
      body.querySelectorAll('[data-exam-reference]').forEach(panel=>panel.addEventListener('toggle',async()=>{
        if(!panel.open||panel.dataset.loading||panel.dataset.loaded)return;
        panel.dataset.loading='1';
        const snapshot=data.tasks[Number(panel.dataset.examReference)],ref=panel.querySelector('[role=status]');
        ref.innerHTML=loading('Открываем эталон…');
        try{
          const source=await api(P+'task/'+encodeURIComponent(snapshot.qid));
          if(!currentDialog(token)||!ref.isConnected)return;
          if((source.html_display||source.text||'')!==(snapshot.html_display||snapshot.text||'')){
            ref.textContent='Условие в каталоге изменилось. Эталон нельзя переносить на этот сохранённый вариант.';
          }else{
            const answer=source.teacher_answer||(!source.prototype?source.bank_answer:undefined);
            const label=source.teacher_answer?'Эталон учителя':'Ответ из источника';
            const sol=source.solution_is_html?source.solution:esc(source.solution||'');
            ref.innerHTML=`${answer!=null&&answer!==''?`<p><b>${label}:</b> ${esc(answer)}</p>`:''}
              ${source.prototype?'<p class="t-feedback" data-kind="error">Это решение прототипа, не эталон данного задания.</p>':''}
              ${sol?`<div class="t-task-body">${sol}</div>`:''}`;
            if(!ref.textContent.trim()&&!ref.querySelector('img'))ref.textContent='Для задания нет опубликованного решения или ключа.';
            window.typesetTaskMath?.(ref);
          }
          panel.dataset.loaded='1';
        }catch(e){if(ref.isConnected)ref.textContent='Не удалось открыть эталон. Сверните и откройте его снова. '+e.message;}
        finally{delete panel.dataset.loading;}
      }));
      body.querySelectorAll('form[data-exam-form]').forEach(f=>f.onsubmit=async e=>{
        e.preventDefault();const n=Number(f.dataset.examForm),b=e.submitter||f.querySelector('button');
        const parts=new FormData(f),points=parts.get('points');
        if(points==null||points===''){
          feedback(f.querySelector('[data-exam-status]'),'Сначала выберите баллы.','error');return;
        }
        b.disabled=true;
        try{
          await action(P+'exams/'+id+'/grade',{qid:data.tasks[n].qid,points:Number(points),comment:parts.get('comment')});
          if(currentDialog(token)){
            const rest=pending.filter(i=>i!==n);
            const next=waitOnly?(rest.find(i=>i>n)??rest[0]??null):n;
            await examDetails(id,{opened:next,onlyPending:waitOnly,saved:n,back});
          }
        }catch(e){if(b.isConnected)feedback(f.querySelector('[data-exam-status]'),e.message,'error');}
        finally{if(b.isConnected)b.disabled=false;}
      });
    }catch(e){if(currentDialog(token))body.innerHTML=empty('Экзамен не открыт',e.message);}
  }
  T.openExam=(id,qid,back)=>examDetails(id,{qid,back,onlyPending:false});
  $('teacher-variant-form').onsubmit=async e=>{
    e.preventDefault();const b=e.submitter||e.target.querySelector('button'),out=$('teacher-variant-result');b.disabled=true;
    feedback(out,'Подбираем задания…');
    try{
      const v=await action('/api/v2/variants',{seed:$('teacher-seed').value.trim()});
      feedback(out,'Вариант № '+v.code+' · '+v.tasks.length+' заданий. '+(v.complete?'Доступен полный экзамен.':'Тренировка. Для экзамена нужен полный связанный блок №1–5.'),'ok');
      const copy=document.createElement('button');copy.className='t-button t-subtle t-small';copy.textContent='Копировать номер';copy.type='button';
      copy.onclick=async()=>{try{await navigator.clipboard.writeText(v.code);copy.textContent='Скопировано';}catch{copy.textContent=v.code;}};
      out.append(document.createElement('br'),copy);
    }catch(e){feedback(out,e.message,'error');}
    finally{b.disabled=false;}
  };
  $('teacher-answer-form').onsubmit=async e=>{
    e.preventDefault();const b=e.submitter||e.target.querySelector('button'),out=$('teacher-answer-result');b.disabled=true;
    feedback(out,'');
    try{
      const qid=$('correct-qid').value.trim(),answer=$('correct-answer').value.trim();
      if(!qid||!answer)throw Error('Введите ID задания и проверенный ответ.');
      await action(P+'answer',{qid,answer});
      feedback(out,'Эталон для '+qid+' сохранён. Источник не изменён.','ok');
    }catch(e){feedback(out,e.message,'error');}
    finally{b.disabled=false;}
  };
  $('review-refresh').onclick=loadReview;
  T.registerPanel('review',loadReview);
})();
