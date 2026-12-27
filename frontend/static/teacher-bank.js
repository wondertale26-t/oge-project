/* Teacher bank: obtain permission offline, then one preview → import flow for both ZIP types. */
(() => {
  'use strict';
  const T=window.ogeTeacher,{$,esc,fmt,fmtDate,empty,feedback,loading,api,showDialog,currentDialog}=T;
  const root='/api/v2/teacher/bank/';
  let token=0,request=null,uploading=false,blob=null,url=null;
  const holder=$('source-preview'),form=$('source-preview-form'),notice=$('bank-import-result');
  const controls=['source-number','source-limit','source-url','source-zip','source-compare','source-reset'];
  const actionLabels={preview:'Предпросмотр',import:'Добавление',archive:'В архив',restore:'Восстановление',classify:'Разметка подтемы'};

  function stage(n){
    for(const li of document.querySelectorAll('.t-steps [data-step]')){
      if(Number(li.dataset.step)===n)li.setAttribute('aria-current','step');
      else li.removeAttribute('aria-current');
    }
  }
  function link(value){
    try{
      const u=new URL(String(value||'').trim());
      return u.protocol==='https:'&&!u.username&&!u.password?u.href:'';
    }catch{return '';}
  }
  function unlock(){
    uploading=false;
    controls.forEach(id=>$(id).disabled=false);
    $('source-import').disabled=false;
    $('source-open').disabled=!link($('source-url').value);
  }
  function reset(clearFile=false){
    if(uploading)return;
    ++token;
    request?.abort();request=null;
    blob=null;holder.replaceChildren();$('source-commit-actions').hidden=true;
    if(url){URL.revokeObjectURL(url);url=null;}
    feedback(notice,'');stage(1);
    if(clearFile)form.reset();
    unlock();
  }
  function phaseText(o,isImport){
    const labels={queued:'Получаем архив…',reading:'Читаем архив…',scanning:'Проверяем сохранённые страницы…',
      checking:'Проверяем задания и изображения…',packaging:'Собираем проверенный пакет…',saving:'Сохраняем в локальный банк…'};
    const label=labels[o.phase];if(!label)return '';
    if(!o.total||o.phase==='queued')return label;
    if(o.phase==='reading')return label+' '+fmt(o.done/1024)+' из '+fmt(o.total/1024)+' КБ';
    return label+' '+fmt(o.done)+' из '+fmt(o.total);
  }
  function send(path,params,file,isImport=false){
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest(),id=crypto.randomUUID();
      request=xhr;
      params.set('progress_id',id);
      let stop=false,sent=false,queryBusy=false;
      const stopPolling=()=>{stop=true;clearInterval(timer);if(request===xhr)request=null;};
      const timer=setInterval(async ()=>{
        if(!sent||stop||queryBusy)return;
        queryBusy=true;
        try{const o=await api(root+'progress/'+id);if(!stop){const msg=phaseText(o,isImport);if(msg)feedback(notice,msg);}}
        catch{/* local response still decides whether the operation succeeded */}
        finally{queryBusy=false;}
      },450);
      xhr.open('POST',root+path+'?'+params.toString());xhr.responseType='json';
      xhr.upload.onprogress=e=>{
        if(e.lengthComputable)feedback(notice,'Передаём ZIP: '+Math.min(100,Math.round(100*e.loaded/e.total))+'%.');
      };
      xhr.upload.onload=()=>{sent=true;feedback(notice,isImport?'Проверяем пакет перед записью…':'Читаем ZIP и проверяем рисунки…');};
      xhr.onload=()=>{
        stopPolling();const d=xhr.response||{};
        if(xhr.status>=200&&xhr.status<300)resolve(d);
        else reject(Error(typeof d.detail==='string'?d.detail:'Импорт не выполнен. Проверьте файл и вход в кабинет.'));
      };
      xhr.onerror=()=>{
        stopPolling();reject(Error(isImport?'Связь прервалась. Обновите журнал и проверьте, завершился ли импорт.':'Не удалось передать ZIP. Проверьте, что сервер запущен.'));
      };
      xhr.onabort=()=>{stopPolling();reject(new DOMException('Отменено','AbortError'));};
      const data=new FormData();data.append('archive',file,isImport?'oge-originals.zip':file.name);
      feedback(notice,isImport?'Готовим подтверждённый архив…':'Готовим ZIP к передаче…');
      xhr.send(data);
    });
  }
  function drawPreview(data){
    const rows=data.tasks||[];
    const summary=data.summary||{};
    const count=rows.length;
    const kinds=Object.entries(summary.numbers||{}).filter(([,k])=>k>0).map(([n,k])=>'№'+n+' × '+k).join(' · ');
    holder.innerHTML=`<div class="t-card-head"><h3>Готово к просмотру: ${fmt(count)}</h3>
      ${summary.complete_blocks?`<span class="t-count">Связанные комплекты: ${fmt(summary.complete_blocks)}</span>`:''}</div>
      ${kinds?'<p>'+esc(kinds)+'</p>':''}${rows.map(t=>{
        const safe=link(t.url);
        const opts=Array.isArray(t.options)?t.options:[];
        const codes=t.classification_status==='mapped'?(t.zones||[t.zone]).join(', '):'Подтема не назначена';
        const provenance=t.source_provenance||{};
        const sourceLabels=[t.source_code,t.source_category,provenance.document,
          provenance.condition_pages?.length?'стр. '+provenance.condition_pages.join(', '):''].filter(Boolean);
        return `<details class="t-task-preview" ${count<=2?'open':''}><summary><b>№${esc(t.number)} · ${esc(t.qid)}</b>
          ${t.block_id?'<span class="t-pill">Блок '+esc(t.block_id)+'</span>':''}</summary>
          <p class="t-bank-attribution"><span class="t-pill ${t.classification_status==='mapped'?'t-good':'t-warn'}">${esc(codes)}</span>
            ${sourceLabels.length?`<span>${esc(sourceLabels.join(' · '))}</span>`:''}</p>
          <div class="t-task-body">${t.preview_html||''}</div>
          ${opts.length&&!(t.options_embedded===true || (t.preview_html||'').includes('oge-answer-options'))?`<ol>${opts.map(o=>'<li>'+esc(o.text??o)+'</li>').join('')}</ol>`:''}
          <details class="t-disclosure"><summary>${t.answer_only?'Опубликованный ключ':t.response_kind==='extended'?'Решение и критерии':'Решение и ответ'}</summary>
          ${t.answer_only?'<p>Источник не публикует ход решения.</p>':`<div class="t-task-body">${t.solution_preview_html||t.preview_solution||''}</div>`}
          <p>Ответ: ${esc(t.answer!==null&&t.answer!==undefined&&t.answer!==''?t.answer:'Проверяет учитель')}</p></details>
          ${safe?`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">Открыть источник</a>`:'<small>Ссылка на источник отсутствует.</small>'}
          </details>`;
      }).join('')}`;
    if(data.missing_url){
      feedback(notice,'Укажите HTTPS-ссылку на источник и повторите предпросмотр. Для пакетных материалов укажите ссылки в архиве.','error');
      return;
    }
    if(!data.bundle||!count){feedback(notice,'Нет заданий для добавления. Проверьте выбор номера и файлы архива.','error');return;}
    blob=new Blob([Uint8Array.from(atob(data.bundle),c=>c.charCodeAt(0))],{type:'application/zip'});
    url=URL.createObjectURL(blob);
    $('source-download').href=url;$('source-download').download='oge-originals.zip';
    $('source-commit-actions').hidden=false;
    feedback(notice,'Предпросмотр готов. Проверьте условие, рисунки и ответы. Банк ещё не изменён.','ok');
  }
  form.onsubmit=async e=>{
    e.preventDefault();if(uploading)return;
    const f=$('source-zip').files[0];
    if(!f||!f.size||f.size>30000000){feedback(notice,'Выберите непустой ZIP до 30 МБ.','error');return;}
    const source=$('source-url').value.trim();
    if(source&&!link(source)){feedback(notice,'Используйте HTTPS-ссылку без логина и пароля.','error');return;}
    reset();const n=++token;
    const params=new URLSearchParams();
    if(source)params.set('source_url',source);
    if($('source-number').value)params.set('number',$('source-number').value);
    if($('source-limit').value)params.set('limit',$('source-limit').value);
    $('source-compare').disabled=true;stage(2);
    try{
      const data=await send('preview-html',params,f);
      if(n===token){stage(3);drawPreview(data);}
    }catch(e){if(n===token&&e.name!=='AbortError'){stage(1);feedback(notice,e.message,'error');}}
    finally{if(n===token){unlock();loadBank();}}
  };
  $('source-import').onclick=async()=>{
    if(!blob||uploading)return;
    uploading=true;
    controls.forEach(id=>$(id).disabled=true);
    $('source-import').disabled=true;$('source-open').disabled=true;
    stage(4);
    try{
      const result=await send('import',new URLSearchParams(),blob,true);
      $('source-commit-actions').hidden=true;blob=null;
      if(url){URL.revokeObjectURL(url);url=null;}
      feedback(notice,'Добавлено: '+fmt(result.imported)+'. Перезапустите приложение, чтобы обновить каталог.','ok');
    }catch(e){stage(3);feedback(notice,e.message,'error');}
    finally{unlock();loadBank();}
  };
  for(const id of ['source-number','source-limit','source-url','source-zip']) $(id).addEventListener(id==='source-url'?'input':'change',()=>reset());
  $('source-reset').onclick=()=>reset(true);
  $('source-open').onclick=()=>{const chosen=link($('source-url').value);if(chosen)window.open(chosen,'_blank','noopener,noreferrer');};

  let rev=0;
  async function loadBank(focusId){
    const n=++rev;
    const metrics=$('bank-metrics'),places=[$('bank-blocks'),$('bank-history'),$('bank-sections'),$('bank-quality')];
    if(!metrics.textContent){metrics.innerHTML=loading('Сверяем банк…');places.forEach(p=>{p.innerHTML=loading();});}
    const topicLoad=loadTopics(focusId);
    const result=await Promise.allSettled([api('/api/admin/passport'),api(root+'import-status'),api(root+'history'),api(root+'quality')]);
    if(n!==rev)return;
    const [pass,s,h,q]=result.map(r=>r.status==='fulfilled'?r.value:null);
    if(!s||!pass){
      metrics.innerHTML=empty('Сводка банка недоступна',result.find(r=>r.status==='rejected')?.reason?.message||'Обновите страницу.');
    }else{
      const pending=s.waiting_restart||s.topic_changes||s.blocks?.some(b=>b.waiting_restart);
      const positions=Object.values(s.counts||{}).filter(n=>n>0).length;
      metrics.innerHTML=`<div class="t-stack"><div class="t-metrics">
        ${tile('В каталоге',pass.total,'Карточки для работы') }
        ${tile('С иллюстрациями',pass.with_images,'Рисунки в условии') }
        ${tile('Готовые блоки №1–5',s.complete_blocks??0,fmt(s.official_blocks??0)+' основных · '+fmt(s.practice_blocks??0)+' тренировочных') }
        ${tile('Номера по математике',fmt(positions)+' / 25','Полнота экзамена также требует общего блока') }
        </div>${pending?'<p class="t-feedback" data-kind="ok">Есть изменения банка. Каталог обновится после перезапуска приложения.</p>':''}
        ${s.complete_blocks?'' : '<p class="t-feedback">Полного оригинального блока №1–5 пока нет. Обычные и персональные тренировки доступны по имеющимся заданиям.</p>'}
        </div>`;
    }
    drawBlocks(s?.blocks||[]);
    drawHistory(h?.events||[],Boolean(h));
    drawSections(pass||null);
    drawQuality(q||null);
    await topicLoad;
  }
  function tile(title,total,desc){
    return `<article class="t-card t-metric"><span class="t-metric-title">${esc(title)}</span>
      <strong>${esc(typeof total==='number'?fmt(total):total)}</strong><small>${esc(desc)}</small></article>`;
  }
  function drawBlocks(list){
    const box=$('bank-blocks');
    if(!list.length){box.innerHTML=empty('Нет связанных блоков','Загрузите пять связанных заданий №1–5 одним комплектом.');return;}
    box.innerHTML=`<ul class="t-rowlist">${list.map(b=>`<li><div class="t-pair">
      <strong>${esc(b.label||b.id)}</strong><span class="t-pill ${b.archived?'':'t-good'}">${b.archived?'В архиве':'В банке'}</span></div>
      <small>Заданий: ${fmt(b.count)}${b.practice?' · Тренировочный, не ФИПИ':''}${b.waiting_restart?' · Ожидает перезапуска':''}</small>
      <div class="t-pair">${b.source_urls?.length&&link(b.source_urls[0])?`<a href="${esc(link(b.source_urls[0]))}" target="_blank" rel="noopener noreferrer">Источник</a>`:'<span></span>'}
        ${b.editable===false?'<small>Встроенный блок</small>':`<button type="button" class="t-button t-subtle t-small" data-block="${esc(b.id)}">${b.archived?'Восстановить':'В архив'}</button>`}
      </div></li>`).join('')}</ul>`;
    box.querySelectorAll('[data-block]').forEach(btn=>btn.onclick=()=>blockConfirm(list.find(b=>b.id===btn.dataset.block)));
  }
  function blockConfirm(b){
    const {body,token}=showDialog(b.archived?'Восстановить блок':'Убрать блок из новых вариантов',`
      <div class="t-stack"><p><b>${esc(b.id)}</b> · ${fmt(b.count)} заданий.</p>
      <p>После перезапуска ${b.archived?'блок снова появится в каталоге и в новых вариантах.':'блок исчезнет из каталога и новых вариантов. Ранее созданные варианты и изображения останутся доступны.'}</p>
      <div class="t-actions"><button type="button" class="t-button ${b.archived?'t-primary':'t-danger'}" id="block-confirm">${b.archived?'Восстановить':'В архив'}</button>
       <button type="button" class="t-button t-subtle" id="block-cancel">Отмена</button></div><p class="t-feedback" id="block-status" role="status" hidden></p></div>`);
    $('block-cancel').onclick=()=>$('teacher-dialog').close();
    $('block-confirm').onclick=async e=>{
      const btn=e.currentTarget;btn.disabled=true;
      try{
        const uri=root+'blocks/'+encodeURIComponent(b.id)+(b.archived?'/restore':'');
        await api(uri,{method:b.archived?'POST':'DELETE'});
        if(currentDialog(token))$('teacher-dialog').close();
        loadBank();
      }catch(err){if(currentDialog(token))feedback($('block-status'),err.message,'error');}
      finally{if(btn.isConnected)btn.disabled=false;}
    };
  }
  function drawHistory(items,available){
    const b=$('bank-history');
    if(!available){b.innerHTML=empty('Журнал недоступен','Попробуйте обновить раздел.');return;}
    if(!items.length){b.innerHTML=empty('Журнал пока пуст','Здесь будут успешные операции и ошибки импорта.');return;}
    const entry=e=>`<li><div class="t-pair"><b>${esc(actionLabels[e.action]||'Импорт')}</b>
      <span class="t-pill ${e.status==='ok'?'t-good':'t-warn'}">${e.status==='ok'?'Готово':'Ошибка'}</span></div>
      <small>${esc(fmtDate(e.at))} ${esc(String(e.at||'').slice(11,16))} UTC${e.count?' · заданий: '+fmt(e.count):''}</small>${e.detail?'<p>'+esc(e.detail)+'</p>':''}</li>`;
    b.innerHTML=`<ul class="t-history">${items.slice(0,6).map(entry).join('')}</ul>${items.length>6?
      `<details class="t-disclosure"><summary>Более ранние операции</summary><ul class="t-history">${items.slice(6).map(entry).join('')}</ul></details>`:''}`;
  }
  function drawQuality(q){
    const box=$('bank-quality'),count=$('quality-count');
    if(!q){count.textContent='';box.innerHTML=empty('Проверка недоступна');return;}
    const held=q.held||[],repaired=q.repaired||[];
    count.textContent=' · '+fmt(held.length)+' на проверке';
    const rows=list=>`<ul class="t-rowlist">${list.map(item=>`<li><div class="t-pair"><strong>№ ${esc(item.qid)}</strong><small>${esc(item.zone)}</small></div>
        <p>${esc(item.reason)}</p>${link(item.source)?`<a href="${esc(link(item.source))}" target="_blank" rel="noopener noreferrer">Открыть источник ↗</a>`:''}</li>`).join('')}</ul>`;
    box.innerHTML=`<p>Неполные карточки не попадают в новые тренировки. Исходные записи и история сохранены.</p>
      ${held.length?'<h3>Ожидают оригинала</h3>'+rows(held):'<p>Нет карточек, отложенных этой проверкой.</p>'}
      ${repaired.length?'<details><summary>Проверенные исправления: '+fmt(repaired.length)+'</summary>'+rows(repaired)+'</details>':''}`;
  }
  function drawSections(pass){
    const el=$('bank-sections');if(!pass){el.innerHTML=empty('Нет данных');return;}
    el.innerHTML=`<div class="t-table-wrap"><table class="t-data-table t-compact"><thead><tr><th>Тема</th><th>Задания</th><th>С рисунками</th></tr></thead><tbody>
      ${Object.entries(pass.per_section||{}).sort(([a],[b])=>T.alpha.compare(a,b)).map(([n,x])=>{
        const label=pass.section_names?.[n];
        return `<tr><td>${esc(typeof label==='string'?label:label?.name||n)}</td><td>${fmt(x.tasks)}</td><td>${fmt(x.with_images)}</td></tr>`;
      }).join('')}</tbody></table></div>`;
  }
  const topicNumber=$('topic-number'),scope=$('topic-scope'),topicBox=$('topic-rows'),
    topicPages=$('topic-pages'),topicNote=$('topic-result');
  for(let n=1;n<=25;n++)topicNumber.add(new Option('№'+n,String(n)));
  let topicPage=1,topicRev=0;
  async function loadTopics(focusId){
    const value=++topicRev;
    const search=new URLSearchParams({page:String(topicPage),unmapped:String(scope.value!=='all')});
    if(topicNumber.value)search.set('number',topicNumber.value);
    try{
      const data=await api(root+'topics?'+search);
      if(value!==topicRev)return;
      if(!data.tasks.length&&topicPage>1){topicPage=Math.max(1,Math.ceil(data.total/data.size));return loadTopics(focusId);}
      $('topic-count').textContent=fmt(data.total);
      topicBox.innerHTML=data.tasks.length?data.tasks.map(row=>{
        const unresolved=row.classification_status==='unmapped',safe=link(row.url);
        const codes=Object.entries(data.topics||{}).filter(([z])=>z.startsWith(row.number+'.')).sort(([a],[b])=>T.alpha.compare(a,b));
        return `<details class="t-disclosure t-topic-card" data-topic-qid="${esc(row.qid)}">
          <summary><b>№${esc(row.number)} · ${esc(row.source_id||row.qid)}</b> <span class="t-pill ${unresolved?'t-warn':'t-good'}">${esc(unresolved?'Без подтемы':row.zones.join(', '))}</span>${row.waiting_restart?' <span class="t-pill">Нужен перезапуск</span>':''}</summary>
          <div class="t-stack"><p>${esc(row.text)}</p>${safe?`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">Источник</a>`:''}
          <form class="t-topic-form t-stack">
            <label class="t-field">Основная подтема<select name="primary"><option value="">Не назначена</option>${codes.map(([z,label])=>`<option value="${esc(z)}" ${row.zone===z?'selected':''}>${esc(z+' · '+label)}</option>`).join('')}</select></label>
            <fieldset class="t-topic-options" ${!codes.length||unresolved?'hidden':''}><legend>Дополнительные подтемы, если подходят</legend>
              ${codes.map(([z,label])=>`<label ${z===row.zone?'hidden':''}><input type="checkbox" name="extra" value="${esc(z)}" ${z!==row.zone&&row.zones.includes(z)?'checked':''}> ${esc(z+' · '+label)}</label>`).join('')}
            </fieldset>
            <div class="t-actions"><button type="submit" class="t-button t-primary">Сохранить подтемы</button></div>
          </form></div></details>`;
      }).join(''):empty(scope.value==='all'?'Нет импортированных заданий':'Нет заданий без подтемы',
          scope.value==='all'?'Разметка доступна для заданий, добавленных сюда через импорт.':'Оригиналы с заданными кодами можно показать фильтром «Все импортированные».');
      const limit=Math.max(1,Math.ceil(data.total/data.size));
      topicPages.hidden=limit<=1;
      topicPages.innerHTML=limit>1?`<button type="button" class="t-button t-subtle t-small" data-topic-page="-1" ${topicPage<=1?'disabled':''}>Назад</button>
        <span>${topicPage} / ${limit}</span><button type="button" class="t-button t-subtle t-small" data-topic-page="1" ${topicPage>=limit?'disabled':''}>Далее</button>`:'';
      for(const b of topicPages.querySelectorAll('[data-topic-page]'))b.onclick=()=>{topicPage+=Number(b.dataset.topicPage);loadTopics();};
      for(const card of topicBox.querySelectorAll('[data-topic-qid]')){
        const form=card.querySelector('form'),primary=form.elements.namedItem('primary'),extra=form.querySelector('fieldset');
        const qid=card.dataset.topicQid;
        primary.onchange=()=>{
          extra.hidden=!primary.value;
          for(const input of extra.querySelectorAll('input')){
            if(input.value===primary.value)input.checked=false;
            input.parentElement.hidden=input.value===primary.value;
          }
        };
        form.onsubmit=async e=>{
          e.preventDefault();
          const btn=form.querySelector('button');btn.disabled=true;
          feedback(topicNote,'');
          try{
            const zone=primary.value||null;
            const zones=zone?[zone,...Array.from(extra.querySelectorAll('input:checked'),x=>x.value)]:[];
            const result=await api(root+'topics/'+encodeURIComponent(qid),{method:'PATCH',json:{zone,zones}});
            feedback(topicNote,(result.classification_status==='mapped'?'Сохранено: '+result.zones.join(', '):'Подтема снята')+
              '. Каталог обновится после перезапуска приложения.','ok');
            await loadBankAfterTopic(qid);
          }catch(err){feedback(topicNote,err.message,'error');}
          finally{if(btn.isConnected)btn.disabled=false;}
        };
        if(qid===focusId){card.open=true;card.querySelector('summary').focus({preventScroll:true});}
      }
    }catch(err){if(value===topicRev)topicBox.innerHTML=empty('Разметка недоступна',err.message);}
  }
  async function loadBankAfterTopic(qid){
    // Refresh top-level counts and the journal along with the changed classifier row.
    await loadBank(qid);
    if(!Array.from(topicBox.querySelectorAll('[data-topic-qid]')).some(x=>x.dataset.topicQid===qid))
      scope.focus({preventScroll:true});
  }
  for(const field of [topicNumber,scope])field.onchange=()=>{topicPage=1;feedback(topicNote,'');loadTopics();};
  $('bank-refresh').onclick=()=>loadBank();
  T.registerPanel('bank',loadBank);
})();
