/* Teacher workspace: navigation, reporting, profiles, preferences. Bank/review own their panels. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1});
  const fmt = n => number.format(Number(n)||0);
  const pct = n => n==null ? '—' : fmt(n)+'%';
  const dateShort = new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',timeZone:'UTC'});
  const fmtDate = s => /^[0-9]{4}-[0-9]{2}-[0-9]{2}/.test(s||'') ? dateShort.format(new Date(s.slice(0,10)+'T12:00:00Z')) : '—';
  const name = p => [p.last_name,p.first_name].filter(Boolean).join(' ');
  const alpha = new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
  const tidy = value => String(value??'').toLocaleLowerCase('ru').replace(/ё/g,'е').trim();
  const paths = {
    overview:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    chart:'<path d="M3 3v18h18M7 16l4-5 4 2 5-7"/>',
    people:'<circle cx="9" cy="8" r="3"/><path d="M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M17 5a3 3 0 0 1 0 6m5 9v-1a5 5 0 0 0-5-5"/>',
    bank:'<path d="M4 19V5a1 1 0 0 1 1-1h14v16H6a2 2 0 1 1 0-4h13M8 8h7"/>',
    review:'<rect x="4" y="4" width="16" height="17" rx="2"/><path d="M9 4V2m6 2V2M8 12l3 3 5-5"/>',
    settings:'<circle cx="12" cy="12" r="3"/><path d="m12 2 .8 2.4 2.9 1.2 2.3-1.1 2.5 2.5-1.1 2.3 1.2 2.9 2.4.8v1l-2.4.8-1.2 2.9 1.1 2.3-2.5 2.5-2.3-1.1-2.9 1.2L12 24l-.8-2.4-2.9-1.2L6 21.5 3.5 19l1.1-2.3-1.2-2.9L1 13v-1l2.4-.8 1.2-2.9L3.5 6 6 3.5l2.3 1.1 2.9-1.2Z" transform="translate(1 0) scale(.92)"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    print:'<path d="M6 8V3h12v5M6 16H3V8h18v8h-3M6 13h12v8H6zM17 11h1"/>',
  };
  const icon = key => paths[key] ? `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[key]}</svg>` : '';
  const loading = (label='Загружаем данные…') => `<div class="t-loading" role="status">${esc(label)}</div>`;
  const empty = (title,details='') => `<div class="t-empty"><b>${esc(title)}</b>${details?'<p>'+esc(details)+'</p>':''}</div>`;
  const td=(label,content,cls='')=>`<td data-label="${esc(label)}"${cls?' class="'+esc(cls)+'"':''}>${content}</td>`;
  const plural=(n,one,two,many) => {const a=Math.abs(n)%100,b=a%10;return a>=11&&a<=14?many:b===1?one:b>=2&&b<=4?two:many;};
  const duration=(seconds) => {
    const min=Math.round(Math.max(0,seconds)/60);
    return !seconds?'0 мин':!min?'< 1 мин':min<60?min+' мин':Math.floor(min/60)+' ч'+(min%60?' '+min%60+' мин':'');
  };
  function feedback(el,text,kind='info'){
    el.textContent=text;el.hidden=!text;el.dataset.kind=kind;
  }
  async function api(url,opts={}){
    const headers=new Headers(opts.headers||{});
    let body=opts.body;
    if(opts.json!==undefined){headers.set('Content-Type','application/json');body=JSON.stringify(opts.json);}
    const r=await fetch(url,{...opts,headers,body,cache:'no-store'});
    const obj=await r.json().catch(()=>({}));
    if(!r.ok){
      const error=Error(typeof obj.detail==='string'?obj.detail:
        typeof obj.detail?.message==='string'?obj.detail.message:
        r.status===422?'Проверьте значения полей.':'Сервер не смог выполнить запрос.');
      error.code=r.status;
      if(r.status===401 && signed && !opts.allowLogin && url!=='/api/v2/teacher/password') showLogin('Сессия закончилась. Войдите снова.');
      throw error;
    }
    return obj;
  }
  const action = (url,json,method='POST',opts={}) => api(url,{json,method,...opts});
  const panelHooks=new Map();
  const modal=$('teacher-dialog');
  let modalRev=0, modalFocus=null;
  function showDialog(title,markup){
    if(!modal.open)modalFocus=document.activeElement;
    const token=++modalRev;
    $('teacher-dialog-title').textContent=title;
    $('teacher-dialog-body').innerHTML=markup;
    if(!modal.open)modal.showModal();
    modal.scrollTop=0;
    return {body:$('teacher-dialog-body'),token};
  }
  $('teacher-modal-close').onclick=()=>modal.close();
  modal.addEventListener('click',e=>{if(e.target===modal){const r=modal.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close();}});
  modal.addEventListener('close',()=>{
    ++modalRev;$('teacher-dialog-body').replaceChildren();
    if(signed)(modalFocus?.isConnected?modalFocus:$('teacher-main')).focus({preventScroll:true});
  });
  function currentDialog(t){return modal.open&&modalRev===t;}
  window.ogeTeacher={ $,esc,fmt,pct,fmtDate,name,alpha,td,duration,plural,loading,empty,feedback,api,action,showDialog,currentDialog,
    registerPanel(key,fn){panelHooks.set(key,fn);}, navigate(key){if(location.hash==='#'+key)renderPanel(key,false);else location.hash=key;},
    refreshOverview(){if(active==='overview')loadOverview();},taskHTML };

  let signed=false,active='',prefs=null,report=null,listProfiles=[],page=0,reportRev=0,overviewRev=0,profileRev=0;
  let reportAbort=null,askAbort=null,modelTimer=null;
  let filters={cohort:'seed',cls:'',days:7},filtersSaved=false,studentSort='support';
  function remember(){
    try{sessionStorage.setItem('oge-teacher-filters',JSON.stringify(filters));}catch{}
    filtersSaved=true;
  }
  function recover(){
    try {
      const o=JSON.parse(sessionStorage.getItem('oge-teacher-filters')||'null');
      if(o&&['seed','practice'].includes(o.cohort)&&[7,14,30].includes(o.days)&&typeof o.cls==='string'){
        filters={cohort:o.cohort,cls:o.cls,days:o.days};
        filtersSaved=true;
      }
    }catch{}
  }
  function showLogin(message=''){
    $('student-link').onclick=null; signed=false;active='';$('teacher-boot').hidden=true;$('app').style.display='none';
    $('logout-btn').hidden=true;$('student-link').hidden=false;$('login-screen').hidden=false;
    reportAbort?.abort();askAbort?.abort();clearInterval(modelTimer);if(modal.open)modal.close();
    feedback($('err'),message,message?'error':'info');
    $('pw').value='';$('lg').focus({preventScroll:true});
  }
  $('teacher-login-form').onsubmit=async e=>{
    e.preventDefault(); const b=e.submitter||e.target.querySelector('button');
    b.disabled=true;feedback($('err'),'');
    try{
      await action('/api/v2/teacher/login',{login:$('lg').value,password:$('pw').value},'POST',{allowLogin:true});
      $('pw').value='';await enter();
    }catch(err){feedback($('err'),err.message,'error');$('pw').focus();}
    finally{b.disabled=false;}
  };
  $('logout-btn').onclick=async()=>{
    $('logout-btn').disabled=true;
    try{await api('/api/v2/logout',{method:'POST'});try{sessionStorage.removeItem('oge-teacher-filters');}catch{}location.replace('/teacher.html');}
    catch(e){alert(e.message);$('logout-btn').disabled=false;}
  };
  async function enter(){
    signed=true;
    try{prefs=await api('/api/v2/teacher/settings');}
    catch{if(!signed)return;}
    prefs??={display_name:'Учитель',period:7,preferred_provider:'Ollama',preferred_model:''};
    recover();
    applyPreferences(prefs,true);
    $('teacher-boot').hidden=true;$('login-screen').hidden=true;$('logout-btn').hidden=false;$('student-link').hidden=false;
    $('student-link').onclick=async e=>{e.preventDefault();try{await action('/api/v2/logout',{});location.assign('/')}catch(err){alert(err.message)}};$('app').style.display='grid';
    refreshAI();clearInterval(modelTimer);modelTimer=setInterval(refreshAI,35000);
    renderPanel(location.hash.slice(1)||'overview',false);
  }
  async function refreshAI(){if(signed)await window.ogeAIStatus?.();}
  function applyPreferences(p,start){
    $('teacher-name').textContent=p.display_name;
    window.ogeAIPreference={provider:p.preferred_provider,model:p.preferred_model};
    if(start&&!filtersSaved)filters.days=p.period;
  }
  const panels=['overview','analytics','profiles','bank','review','settings'];
  function renderPanel(key,focus=true){
    if(!signed)return;
    const p=panels.includes(key)?key:'overview';
    active=p;
    document.querySelectorAll('.teacher-nav [data-panel]').forEach(a=>{
      if(a.dataset.panel===p) a.setAttribute('aria-current','page');
      else a.removeAttribute('aria-current');
    });
    for(const k of panels)$('view-'+k).hidden=k!==p;
    $('teacher-main').scrollTop=0;
    if(focus)$('teacher-main').focus({preventScroll:true});
    if (p==='overview') loadOverview();
    else if (p==='analytics'){syncFilters();loadReport();}
    else if (p==='profiles') loadProfiles();
    else if (p==='settings') showPreferences();
    else panelHooks.get(p)?.();
  }
  window.addEventListener('hashchange',()=>renderPanel(location.hash.slice(1)));

  function metrics(m){
    const d=m.now,b=m.before;
    const delta=d.accuracy==null||b.accuracy==null?null:Math.round((d.accuracy-b.accuracy)*10)/10;
    return `<div class="t-metrics">
      ${metric('Профили',fmt(m.profile_count),'С входом: '+fmt(m.registered),'people')}
      ${metric('Занимались',fmt(m.active),'Прошлый период: '+fmt(m.previous_active),'overview')}
      ${metric('Точность',pct(d.accuracy),delta===null?(d.checked?fmt(d.checked)+' оценённых попыток':'Нет оценённых попыток'):
        (delta>0?'+':'')+fmt(delta)+' п. п. к прошлому периоду','chart',delta)}
      ${metric('Активное время',duration(d.seconds),'За прошлый период: '+duration(b.seconds),'clock')}
    </div>`;
  }
  function metric(title,val,sub,i,delta=null){
    return `<article class="t-card t-metric"><div class="t-pair"><span class="t-metric-title">${esc(title)}</span>
      <span class="t-metric-icon">${icon(i)}</span></div><strong>${esc(val)}</strong>
      <span class="t-metric-sub ${delta>0?'t-inline-good':delta<0?'t-inline-warn':''}">${esc(sub)}</span></article>`;
  }
  const currentLabel=m=>fmtDate(m.from)+' – '+fmtDate(m.through);
  const pastLabel=m=>fmtDate(m.previous_from)+' – '+fmtDate(m.previous_through);
  const dates=m=>`<p class="t-date">${esc(currentLabel(m))} · сравнение с ${esc(pastLabel(m))}</p>`;
  const query=(f=filters)=>new URLSearchParams({cohort:f.cohort,cls:f.cls,days:f.days}).toString();
  function setSelect(sel,options,selected,label){
    sel.replaceChildren(new Option(label,''),...options.map(o=>new Option(o.label,o.value)));
    sel.value=options.some(o=>o.value===selected)?selected:'';
  }
  function syncFilters(){
    $('analytics-cohort').value=filters.cohort;
    $('analytics-period').value=String(filters.days);
    if(![...$('scope').options].some(o=>o.value===filters.cls)&&filters.cls)
      $('scope').add(new Option(filters.cls,filters.cls));
    $('scope').value=filters.cls;
  }
  function topicRows(items){
    return items.length?`<ul class="t-rowlist">${items.map(t=>`<li><div class="t-pair"><strong>${esc(t.title)}</strong><span class="t-pill t-warn">${pct(t.accuracy)}</span></div>
      <small>${fmt(t.correct)} верно из ${fmt(t.checked)} оценённых ответов</small><span class="t-accuracy" aria-hidden="true"><b style="width:${t.accuracy||0}%"></b></span></li>`).join('')}</ul>`:
      empty('Пока нет подтверждённых трудных тем','Нужно не меньше трёх оценённых попыток по теме.');
  }
  $('overview-cohort').onchange=()=>{
    filters.cohort=$('overview-cohort').value;filters.cls='';$('analytics-cohort').value=filters.cohort;
    loadOverview();
  };
  async function loadOverview(){
    $('overview-cohort').value=filters.cohort;
    const out=$('overview-content'),n=++overviewRev;
    out.innerHTML=loading('Собираем сводку…');
    try{
      const m=await api('/api/v2/teacher/report?'+query({cohort:filters.cohort,cls:'',days:prefs.period}));
      if(n!==overviewRev)return;
      out.innerHTML=`<div class="t-stack">
        <div class="t-card-head"><h2>Последние ${m.days} ${plural(m.days,'день','дня','дней')}</h2>${dates(m)}</div>
        ${metrics(m)}
        <div class="t-split">
          <section class="t-card t-stack"><div><h2>Что повторить</h2><p>Темы с точностью ниже 70% и как минимум тремя попытками.</p></div>${topicRows(m.weak_topics)}</section>
          <section class="t-card t-stack"><div><h2>Следующие шаги</h2><p>Выберите, с чего начать сегодня.</p></div>
            <ul class="t-rowlist">
              <li><div class="t-pair"><div><b>Сравнить классы</b><small>Поменяйте период и откройте нужный класс.</small></div><a class="t-button t-subtle t-small" href="#analytics">Сравнить</a></div></li>
              <li><div class="t-pair"><div><b>Проверить ответы</b><small>Откройте очередь и историю экзаменов.</small></div><a class="t-button t-subtle t-small" href="#review">К проверке</a></div></li>
              <li><div class="t-pair"><div><b>Пополнить банк</b><small>Загрузите сохранённые задания и рисунки.</small></div><a class="t-button t-subtle t-small" href="#bank">Открыть банк</a></div></li>
            </ul>
          </section>
        </div></div>`;
    }catch(e){if(n===overviewRev)useRetry(out,e.message,loadOverview);}
  }
  function useRetry(out,message,fn){
    out.innerHTML=empty('Не удалось загрузить',message)+'<button type="button" class="t-button t-subtle t-small">Повторить</button>';
    out.querySelector('button').onclick=fn;
  }
  $('print-report').onclick=()=>{if(report)window.print();};
  $('analytics-filters').onsubmit=e=>e.preventDefault();
  $('analytics-cohort').onchange=()=>{
    filters={...filters,cohort:$('analytics-cohort').value,cls:''}; remember(); syncFilters();loadReport();
  };
  $('scope').onchange=()=>{filters.cls=$('scope').value;remember();loadReport();};
  $('analytics-period').onchange=()=>{filters.days=Number($('analytics-period').value);remember();loadReport();};
  function setReportAsk(enabled,reason=''){
    $('teacher-ai-send').disabled=!enabled;
    $('teacher-ai-question').disabled=!enabled;
    $('teacher-ai-quick').querySelectorAll('button').forEach(button=>button.disabled=!enabled);
    const status=$('teacher-ai-availability');
    status.textContent=reason;status.hidden=!reason;
  }
  async function loadReport(){
    const out=$('analytics-content'),revision=++reportRev;
    reportAbort?.abort();askAbort?.abort();const abort=new AbortController();reportAbort=abort;
    $('teacher-ai-output').hidden=true;
    $('print-report').disabled=true;
    setReportAsk(false,'Разбор будет доступен после загрузки результатов.');
    report=null;
    out.innerHTML=loading('Вычисляем результаты…');
    try{
      const m=await api('/api/v2/teacher/report?'+query(),{signal:abort.signal});
      if(revision!==reportRev)return;
      if(filters.cls&&!m.classes.some(c=>c.cls===filters.cls)){
        filters.cls='';remember();return loadReport();
      }
      report=m;
      setSelect($('scope'),m.classes.map(c=>({value:c.cls,label:'Класс '+c.cls+' · '+c.count})),m.cls,'Все классы');
      $('print-report').disabled=false;
      const hasGrades=!!(m.now.checked||m.before.checked);
      setReportAsk(hasGrades,hasGrades?'':'Пока нет оценённых попыток по выбранным классам и периоду.');
      renderReport(out,m);
    }catch(e){
      if(e.name!=='AbortError'&&revision===reportRev)useRetry(out,e.message,loadReport);
    }
  }
  function accuracyPlot(m){
    const lists=[m.daily,m.before_daily];
    if(!lists.some(d=>d.some(x=>x.accuracy!=null)))return empty('Нет оценённых попыток','Здесь появится дневная точность по результатам проверки.');
    const w=540,h=202,l=42,r=19,t=11,base=163, n=m.days;
    const x=i=>l+(w-l-r)*(i/(n-1));
    const y=v=>base-(base-t)*v/100;
    const guides=[100,75,50,25,0].map(v=>`<path class="t-gridline" d="M${l} ${y(v)}H${w-r}"/><text x="0" y="${y(v)+4}">${v}%</text>`).join('');
    const lines=lists.map((a,j)=>{
      const key=j?'before':'now';
      let path='',started=false;
      const pts=a.map((d,i)=>{
        if(d.accuracy==null){started=false;return '';}
        path+=(started?'L':'M')+x(i).toFixed(2)+' '+y(d.accuracy).toFixed(2)+' ';
        started=true;
        return `<circle class="t-point-${key}" cx="${x(i)}" cy="${y(d.accuracy)}" r="${n>14?2.45:3.25}"><title>${esc(fmtDate(d.date))}: ${pct(d.accuracy)} (${d.correct}/${d.checked})</title></circle>`;
      }).join('');
      return `<path class="t-line-${key}" d="${path}"/>${pts}`;
    }).join('');
    const axis=`<text x="${l}" y="190">${esc(fmtDate(m.daily[0].date))}</text><text x="${w-r}" y="190" text-anchor="end">${esc(fmtDate(m.daily[n-1].date))}</text>`;
    return `<svg class="t-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Дневная точность: текущий и предыдущий периоды">${guides}${lines}${axis}</svg>
      <div class="t-chart-legend"><span><i></i>Текущий период</span><span><i></i>Предыдущий (те же дни по порядку)</span></div>`;
  }
  function attemptPlot(m){
    if(!m.daily.some(x=>x.total))return empty('За этот период попыток нет','График будет обновляться по мере занятий.');
    const w=540,h=202,l=37,r=17,t=12,base=163, n=m.days,bw=(w-l-r)/n;
    const max=Math.max(...m.daily.map(d=>d.total));
    const step=Math.max(1,Math.ceil(max/4));
    const guides=[0,1,2,3,4].map(k=>{
      const y=base-(base-t)*k/4;
      return `<path class="t-gridline" d="M${l} ${y}H${w-r}"/><text x="0" y="${y+4}">${k*step}</text>`;
    }).join('');
    const bars=m.daily.map((d,i)=>{
      const x=l+i*bw+bw*.21,h1=(base-t)*d.total/(step*4),h2=(base-t)*d.checked/(step*4);
      return `<g><title>${esc(fmtDate(d.date))}: ${d.total} попыток, оценено ${d.checked}</title>
        <rect class="t-bar-now" x="${x}" y="${base-h1}" width="${bw*.57}" height="${h1}" rx="2"/>
        <rect class="t-bar-checked" x="${x}" y="${base-h2}" width="${bw*.57}" height="${h2}" rx="2"/></g>`;
    }).join('');
    return `<svg class="t-svg" viewBox="0 0 ${w} ${h}" role="img" aria-label="Ежедневные общие и оценённые попытки">
      ${guides}${bars}<text x="${l}" y="190">${esc(fmtDate(m.daily[0].date))}</text>
      <text x="${w-r}" y="190" text-anchor="end">${esc(fmtDate(m.daily[n-1].date))}</text></svg>
      <div class="t-chart-legend"><span><i></i>Ещё не оценено (над цветным столбцом)</span><span><i></i>Оценено</span></div>`;
  }
  function dateTable(m){
    return `<details class="t-disclosure"><summary>Числа по дням</summary>
      <div class="t-table-wrap t-table-date"><table class="t-data-table t-compact"><thead><tr><th>Дата</th><th>Оценено</th><th>Точность</th><th>Активное время</th></tr></thead><tbody>
      ${m.daily.map(d=>`<tr><td>${esc(fmtDate(d.date))}</td><td>${d.checked} / ${d.total}</td><td>${pct(d.accuracy)}</td><td>${esc(duration(d.seconds))}</td></tr>`).join('')}</tbody></table></div></details>`;
  }
  function classRows(m){
    if(!m.class_summary.length)return empty('Нет профилей в срезе','Выберите другую выборку или класс.');
    return `<div class="t-table-wrap"><table class="t-data-table t-compact t-mobile-stack"><thead><tr>
      <th>Класс</th><th>Занимались</th><th>Оценено</th><th>Точность</th><th>Время</th><th><span class="visually-hidden">Действия</span></th>
      </tr></thead><tbody>${m.class_summary.map(c=>`<tr>${td('Класс','<b>'+esc(c.cls)+'</b>')}${td('Занимались',c.active+' из '+c.profile_count)}
      ${td('Оценено',fmt(c.now.checked))}${td('Точность',pct(c.now.accuracy))}${td('Время',esc(duration(c.now.seconds)))}
      ${td('Действия',m.cls?'':`<button type="button" class="t-button t-subtle t-small" data-class="${esc(c.cls)}">Открыть класс</button>`,'t-action-cell')}</tr>`).join('')}</tbody></table></div>`;
  }
  function taskRows(m){
    if(!m.successful_tasks.length)return empty('Пока мало проверенных ответов','Для списка нужно не меньше трёх оценённых попыток по заданию.');
    return `<ul class="t-rowlist">${m.successful_tasks.map(t=>`<li><div class="t-pair">
      <b>${t.number?'№'+t.number+' · ':''}${esc(t.title)}</b><span class="t-pill t-good">${pct(t.accuracy)}</span></div>
      <div class="t-pair"><small>${fmt(t.correct)} из ${fmt(t.checked)} · ID ${esc(t.qid)}</small>
        ${t.can_open?`<button type="button" class="t-button t-subtle t-small" data-task="${esc(t.qid)}">Посмотреть задание</button>`:''}</div></li>`).join('')}</ul>`;
  }
  function studentTable(container,m){
    const arr=[...m.students];
    arr.sort((a,b)=>{
      if(studentSort==='support')return Number(b.support)-Number(a.support)||(b.now.checked-a.now.checked)||alpha.compare(name(a),name(b));
      if(studentSort==='recent')return String(b.last_activity||'').localeCompare(String(a.last_activity||''))||alpha.compare(name(a),name(b));
      return alpha.compare(name(a),name(b));
    });
    if(!arr.length){container.innerHTML=empty('Учеников в этом срезе нет');return;}
    container.innerHTML=`<div class="t-table-wrap"><table class="t-data-table t-mobile-stack"><thead><tr>
      <th>Ученик</th><th>Класс</th><th>Проверено</th><th>Точность</th><th>Последнее занятие</th><th>Отчёт</th>
      </tr></thead><tbody>${arr.map(s=>`<tr>
      ${td('Имя',`<span class="t-person-name">${esc(name(s))}${s.support?'<small>Стоит разобрать ошибки</small>':''}</span>`)}
      ${td('Класс',esc(s.cls))}${td('Проверено',fmt(s.now.checked))}
      ${td('Точность',s.support?'<span class="t-pill t-warn">'+pct(s.now.accuracy)+'</span>':pct(s.now.accuracy))}
      ${td('Последнее занятие',esc(fmtDate(s.last_activity)))}
      ${td('Отчёт',`<button type="button" class="t-button t-subtle t-small" data-profile="${s.id}" aria-label="Отчёт · ${esc(name(s))}">Отчёт</button>`,'t-action-cell')}
      </tr>`).join('')}</tbody></table></div>`;
    container.querySelectorAll('[data-profile]').forEach(btn=>btn.onclick=()=>openProfile(Number(btn.dataset.profile),false));
  }
  function renderReport(out,m){
    out.innerHTML=`<div class="t-stack">
      <div class="t-card-head">
        <div><h2>Результаты ${m.cls?'класса '+esc(m.cls):'выборки'}</h2>
          <div class="t-report-scope"><span class="t-pill">${m.cohort==='seed'?'Тренировочные классы':'Зарегистрированные ученики'}</span>
            <span class="t-pill">${m.cls?'Класс '+esc(m.cls):'Все классы'}</span></div></div>
        <div class="t-stack">${dates(m)}${m.cls?'<button type="button" class="t-button t-subtle t-small" data-class="">Показать все классы</button>':''}</div>
      </div>${metrics(m)}
      <div class="t-chart-grid">
        <section class="t-card t-graphic"><h2>Динамика точности</h2>${accuracyPlot(m)}${dateTable(m)}</section>
        <section class="t-card t-graphic"><h2>Попытки по дням</h2>${attemptPlot(m)}
          <small>Оценено ${fmt(m.now.checked)} из ${fmt(m.now.total)}. Ожидают проверки: ${fmt(m.now.pending)}.</small></section>
      </div>
      <section class="t-card t-stack"><h2>Сводка по классам</h2>${classRows(m)}</section>
      <div class="t-split">
        <section class="t-card t-stack"><h2>Темы для повторения</h2>${topicRows(m.weak_topics)}</section>
        <section class="t-card t-stack"><h2>Что решают успешно</h2>${taskRows(m)}</section>
      </div>
      <section class="t-card t-stack" id="teacher-report-students"><div class="t-card-head"><h2>Кому помочь с подготовкой</h2>
       <label class="t-field" id="report-student-sort-label">Сортировка<select id="report-student-sort"><option value="support">Сначала нужна помощь</option><option value="name">По имени</option><option value="recent">По дате занятий</option></select></label></div>
       <p>Подсказка появляется, если точность ниже 60% при пяти и более оценённых попытках. Это повод разобрать ошибки, а не оценка уровня ученика.</p>
       <div id="report-students"></div></section>
      <div class="t-card"><details class="t-disclosure"><summary>Как посчитаны показатели</summary>
       <p>Дни считаются по UTC. Занимался — отправил ответ на задание или провёл активное время в периоде. Точность — верные самостоятельные ответы / оценённые попытки; ответы наугад считаются неверными. Попытки в ожидании показаны отдельно. Время берётся только из записей активности, без двойного подсчёта времени ответов.</p>
      </details></div>
    </div>`;
    out.querySelectorAll('[data-class]').forEach(btn=>btn.onclick=()=>{
      filters.cls=btn.dataset.class;remember();syncFilters();
      $('teacher-main').scrollTop=0;loadReport();
    });
    out.querySelectorAll('[data-task]').forEach(btn=>btn.onclick=()=>openTask(btn.dataset.task));
    $('report-student-sort').value=studentSort;
    $('report-student-sort').onchange=()=>{studentSort=$('report-student-sort').value;studentTable($('report-students'),m);};
    studentTable($('report-students'),m);
  }
  async function askReport(question,f=filters,sid=null,target=$('teacher-ai-output'),button=$('teacher-ai-send')){
    askAbort?.abort();const abort=new AbortController();askAbort=abort;
    const snapshot=report;
    if(button===$('teacher-ai-send'))setReportAsk(false);
    else button.disabled=true;
    feedback(target,'Анализируем выбранный период…');target.dataset.kind='info';
    try{
      const res=await action('/api/v2/teacher/report/ask',{...f,message:question,student_id:sid},'POST',{signal:abort.signal});
      if(target.isConnected&&!abort.signal.aborted){
        if(window.formatMath)window.formatMath(target,res.answer);
        else target.textContent=res.answer;
        target.hidden=false;
      }
    }catch(e){if(e.name!=='AbortError'&&target.isConnected)feedback(target,e.message,'error');}
    finally{
      if(!abort.signal.aborted&&button.isConnected){
        if(button===$('teacher-ai-send')){if(report===snapshot)setReportAsk(true);}
        else button.disabled=false;
      }
    }
  }
  $('teacher-ai-form').onsubmit=e=>{
    e.preventDefault();if(!report||$('teacher-ai-send').disabled)return;
    askReport($('teacher-ai-question').value.trim()||'Какие темы повторить первыми?');
  };
  $('teacher-ai-quick').querySelectorAll('button').forEach(button=>button.onclick=()=>{
    if(!report)return;
    $('teacher-ai-question').value=button.textContent;
    if(!$('teacher-ai-send').disabled)$('teacher-ai-form').requestSubmit();
  });

  async function workList(){
    const out=$('work-list');
    try{
      const data=await api('/api/v2/teacher/homework');
      out.replaceChildren(...data.map(x=>{
        const el=document.createElement('p');
        el.textContent=x.login+' · '+x.title+' — отправлено '+x.done+' из '+x.title.split(' · ').length+', верно '+x.correct;
        return el;
      }));
    }catch(e){out.textContent=e.message}
  }
  $('assign-refresh').onclick=workList;
  $('assign-subject').onchange=()=>{
    const pre=$('assign-subject').value;
    $('assign-topics').innerHTML=(pre?[1,2,3,4,5,8]:[1,2,3,4,5,8,24]).map(n=>
      '<label><input type="checkbox" value="'+pre+n+'" '+(n<=3?'checked':'')+'> № '+n+'</label>').join('');
  };
  $('assign-subject').onchange();
  $('assign').onsubmit=async e=>{
    e.preventDefault();
    const topics=[...$('assign-topics').querySelectorAll('input:checked')].map(x=>x.value);
    const msg=$('assign-message');
    if(!topics.length){msg.textContent='Выберите хотя бы один номер.';return;}
    const b=e.currentTarget.querySelector('[type=submit]');b.disabled=true;
    try{await action('/api/v2/teacher/homework',{pupil:Number($('assign-to').value),topics},'POST');msg.textContent='Подборка назначена. Ученик увидит её в разделе «Задания учителя».';await workList()}
    catch(er){msg.textContent=er.message}finally{b.disabled=false}
  };
  async function loadProfiles(){
    const out=$('profile-list'),rev=++profileRev;
    out.innerHTML=loading('Загружаем профили…');$('profile-pages').hidden=true;
    try{
      const rows=await api('/api/v2/teacher/profiles');
      if(rev!==profileRev)return;
      listProfiles=rows;
      $('assign-to').replaceChildren(...rows.filter(p=>p.login).map(p=>new Option(name(p)+' · '+p.cls+' · '+p.login,p.id)));
      workList();
      const choices=[...new Set(rows.map(r=>r.cls))].sort(alpha.compare);
      setSelect($('profile-filter'),choices.map(v=>({label:v,value:v})),$('profile-filter').value,'Все классы');
      drawProfiles();
    }catch(e){if(rev===profileRev)useRetry(out,e.message,loadProfiles);}
  }
  const PAGE=12;
  function drawProfiles(){
    const out=$('profile-list'),q=tidy($('profile-search').value),cls=$('profile-filter').value,order=$('profile-sort').value;
    const rows=listProfiles.filter(p=>(!cls||p.cls===cls)&&(!q||tidy([name(p),p.cls,p.login].join(' ')).includes(q)));
    rows.sort((a,b)=>{
      if(order==='class')return alpha.compare(a.cls,b.cls)||alpha.compare(name(a),name(b));
      if(order==='new')return b.id-a.id;
      if(order==='access')return Number(!!b.login)-Number(!!a.login)||alpha.compare(name(a),name(b));
      return alpha.compare(name(a),name(b));
    });
    $('profile-count').textContent=fmt(rows.length)+' из '+fmt(listProfiles.length);
    const pages=Math.ceil(rows.length/PAGE);page=Math.max(0,Math.min(page,pages-1));
    if(!rows.length){
      out.innerHTML=empty('Нет подходящих профилей','Измените класс или очистите строку поиска.');
      $('profile-pages').hidden=true;return;
    }
    out.innerHTML=`<div class="t-table-wrap"><table class="t-data-table t-mobile-stack"><thead><tr><th>Профиль</th><th>Класс</th><th>Логин</th><th>Карточка</th></tr></thead><tbody>
      ${rows.slice(page*PAGE,page*PAGE+PAGE).map(p=>`<tr>${td('Профиль',`<span class="t-person-name">${esc(name(p))}<small>${p.demo?'Тренировочный класс':'Ученик'}</small></span>`)}
      ${td('Класс',esc(p.cls))}${td('Логин',p.login?esc(p.login):'Только статистика')}
      ${td('Действия',`<button type="button" class="t-button t-subtle t-small" data-open-profile="${p.id}" aria-label="Открыть профиль · ${esc(name(p))}">Открыть профиль</button>`,'t-action-cell')}</tr>`).join('')}</tbody></table></div>`;
    out.querySelectorAll('[data-open-profile]').forEach(b=>b.onclick=()=>openProfile(Number(b.dataset.openProfile),true));
    const nav=$('profile-pages');nav.hidden=pages<=1;
    nav.innerHTML=`<button type="button" id="profiles-prev" class="t-button t-subtle t-small" ${page===0?'disabled':''}>Назад</button>
      <span>Страница ${page+1} из ${pages}</span>
      <button type="button" id="profiles-next" class="t-button t-subtle t-small" ${page+1>=pages?'disabled':''}>Вперёд</button>`;
    $('profiles-prev').onclick=()=>{page--;drawProfiles();};
    $('profiles-next').onclick=()=>{page++;drawProfiles();};
  }
  for(const id of ['profile-search','profile-filter','profile-sort'])$(id).addEventListener(id==='profile-search'?'input':'change',()=>{page=0;drawProfiles();});
  async function openProfile(id,manage,days=filters.days){
    const dst=showDialog('Карточка ученика',loading('Загружаем учебную историю…'));
    try{
      const p=await api('/api/v2/teacher/profiles/'+id+'?days='+days);
      if(!currentDialog(dst.token))return;
      showProfile(p,manage);
    }catch(e){if(currentDialog(dst.token))dst.body.innerHTML=empty('Профиль не открыт',e.message);}
  }
  function showProfile(p,manage){
    const m=p.report;
    const {body,token}=showDialog(name(p),`<div class="t-stack">
      <div class="t-pair"><p><b>Класс ${esc(p.cls)}</b> · ${p.login?'Логин '+esc(p.login):'Профиль без входа'} · ${p.demo?'Тренировочный класс':'Ученик'}</p>
      <label class="t-field">Период<select id="person-period">${[7,14,30].map(d=>`<option value="${d}" ${d===m.days?'selected':''}>${d} дней</option>`).join('')}</select></label></div>
      ${manage?`<section class="t-card t-stack"><div><h3>Данные и доступ</h3><p>Изменения не затрагивают попытки и учебный план, пока профиль не удалён.</p></div>
        <div class="t-actions"><button type="button" id="edit-profile" class="t-button t-primary">Редактировать</button>
        ${p.login?'<button type="button" id="reset-profile-pw" class="t-button t-subtle">Сбросить пароль</button>':''}
        ${p.demo?'<span class="t-pill">Профиль защищён</span>':'<button type="button" id="delete-profile" class="t-button t-danger">Удалить профиль</button>'}</div></section>`:''}
      <div class="t-metrics">
        ${metric('Оценено',fmt(m.now.checked),fmt(m.now.total)+' попыток','review')}
        ${metric('Точность',pct(m.now.accuracy),'Раньше: '+pct(m.before.accuracy),'chart')}
        ${metric('Занятия',duration(m.now.seconds),'За выбранные дни','clock')}
        ${metric('Учебный план',fmt(p.plan_count),p.plan_count?'Учебных интервалов':'Пока не составлен','overview')}
      </div>
      <section class="t-card t-graphic"><h3>Динамика и активность</h3>${dates(m)}${accuracyPlot(m)}${dateTable(m)}</section>
      <section class="t-card t-stack"><h3>Темы для повторения</h3>${topicRows(m.weak_topics)}
      ${p.causes.length?`<p>Частые причины ошибок: ${p.causes.map(x=>esc(x.label)+' ('+fmt(x.n)+')').join('; ')}.</p>`:''}</section>
      <section class="t-card t-stack"><div><h3>Недавние попытки</h3><p>До 10 записей за выбранный период. Откройте запись, чтобы посмотреть ответ ученика.</p></div>
      ${p.recent.length?`<ul class="t-rowlist">${p.recent.map(a=>{
        const state=a.grading_status==='pending'?['Ожидает проверки','']:a.is_guessed?['Наугад','t-warn']:
          a.is_correct?['Верно','t-good']:a.has_answer?['Неверно','t-warn']:['Без ответа',''];
        const n=String(a.kes_code||'').match(/^([1-9][0-9]?)\./)?.[1];
        return `<li><div class="t-pair"><span><b>${n?'Задание №'+n:'Задание'}</b><small>${esc(fmtDate(a.created_at))} · ${a.mode==='exam'?'Экзамен':'Тренировка'} · ID ${esc(a.qid)}</small></span>
        <span class="t-pill ${state[1]}">${state[0]}</span></div>
        <details class="t-disclosure" data-attempt="${a.id}"><summary>Открыть ответ</summary><div class="t-attempt-result t-stack" data-attempt-body role="status"></div></details></li>`;
      }).join('')}</ul>`:empty('Попыток пока нет','Ученик ещё не отправлял ответов в выбранном периоде.')}</section>

      </div>`);
    $('person-period').onchange=()=>openProfile(p.id,manage,Number($('person-period').value));
    body.querySelectorAll('[data-attempt]').forEach(details=>details.addEventListener('toggle',()=>{
      if(details.open&&!details.dataset.loading&&!details.dataset.loaded){
        showAttempt(p.id,details,token,()=>openProfile(p.id,manage,m.days));
      }
    }));
    if (manage) {
      $('edit-profile').onclick=()=>editProfile(p,m.days);
      if(p.login)$('reset-profile-pw').onclick=()=>resetPassword(p,m.days);
      if(!p.demo)$('delete-profile').onclick=()=>deleteProfile(p);
    }
  }
  async function showAttempt(student,details,token,back){
    const dst=details.querySelector('[data-attempt-body]');
    details.dataset.loading='1';
    dst.innerHTML=loading('Открываем ответ…');
    try{
      const data=await api('/api/v2/teacher/profiles/'+student+'/attempts/'+details.dataset.attempt);
      if(!currentDialog(token)||!dst.isConnected)return;
      const answer=String(data.user_answer||'').trim();
      dst.innerHTML=`<h3>Ответ ученика</h3>${answer?`<pre class="t-task-answer">${esc(answer)}</pre>`:'<p>Ответ отсутствует.</p>'}`;
      if(data.mode==='exam'){
        if(data.exam_id&&typeof window.ogeTeacher.openExam==='function'){
          const link=document.createElement('button');
          link.type='button';link.className='t-button t-subtle t-small';link.textContent='Открыть задание в сохранённом экзамене';
          link.onclick=()=>window.ogeTeacher.openExam(data.exam_id,data.qid,back);dst.append(link);
        }else{
          const note=document.createElement('p');note.textContent='Сохранённый экзамен недоступен. Ответ остался в истории.';dst.append(note);
        }
      }else{
        const condition=document.createElement('details');
        condition.className='t-disclosure';condition.innerHTML='<summary>Условие и сверка с каталогом</summary><div class="t-stack"></div>';
        dst.append(condition);
        condition.addEventListener('toggle',async()=>{
          if(!condition.open||condition.dataset.loading||condition.dataset.loaded)return;
          condition.dataset.loading='1';
          const inner=condition.querySelector('div');
          inner.innerHTML=loading('Открываем карточку…');
          try{
            const task=await api('/api/v2/teacher/task/'+encodeURIComponent(data.qid));
            if(!currentDialog(token)||!inner.isConnected)return;
            inner.innerHTML=taskHTML(task,true);
            window.typesetTaskMath?.(inner);condition.dataset.loaded='1';
          }catch(e){
            if(currentDialog(token)&&inner.isConnected)inner.innerHTML=empty('Карточка недоступна',e.message);
          }finally{delete condition.dataset.loading;}
        });
      }
      details.dataset.loaded='1';
    }catch(e){
      if(currentDialog(token)&&dst.isConnected)dst.innerHTML=empty('Ответ не открыт',e.message+' Сверните и снова откройте запись, чтобы повторить.');
    }finally{delete details.dataset.loading;}
  }
  function formInModal(title,content,submit,handler,back=null){
    const {body,token}=showDialog(title,`<form class="t-stack" id="teacher-modal-form">${content}
     <p class="t-feedback" id="teacher-form-status" role="status" hidden></p>
     <div class="t-actions"><button class="t-button t-primary" type="submit">${esc(submit)}</button><button type="button" class="t-button t-subtle" id="teacher-form-back">${back?'Назад':'Отмена'}</button></div>
     </form>`);
    $('teacher-form-back').onclick=()=>back?back():modal.close();
    $('teacher-modal-form').onsubmit=async e=>{
      e.preventDefault();
      const btn=e.target.querySelector('[type=submit]');btn.disabled=true;
      try{await handler(Object.fromEntries(new FormData(e.target)),token);}
      catch(err){if(currentDialog(token))feedback($('teacher-form-status'),err.message,'error');}
      finally{if(btn.isConnected)btn.disabled=false;}
    };
    return body;
  }
  function editProfile(p,days){
    const opts=(list,selected)=>list.map(([val,label])=>`<option value="${esc(val)}" ${val===selected?'selected':''}>${esc(label)}</option>`).join('');
    const match=/^(\d+)(.*)$/.exec(p.cls)||['','9',''];
    const letters=[['','Без буквы'],...[...'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'].map(c=>[c,c])];
    formInModal('Изменить профиль',`<p>Используйте учебный псевдоним, не личные данные.</p>
      <div class="t-split"><label class="t-field">Фамилия / часть псевдонима<input name="last_name" maxlength="60" required value="${esc(p.last_name)}"></label>
      <label class="t-field">Имя / часть псевдонима<input name="first_name" maxlength="60" required value="${esc(p.first_name)}"></label></div>
      <div class="t-split"><label class="t-field">Параллель<select name="grade">${opts(Array.from({length:11},(_,i)=>[String(i+1),String(i+1)]),match[1])}</select></label>
      <label class="t-field">Буква класса<select name="letter">${opts(letters,match[2])}</select></label></div>`,'Сохранить профиль',
      async(f,token)=>{
        await action('/api/v2/teacher/profiles/'+p.id,{first_name:f.first_name,last_name:f.last_name,cls:f.grade+f.letter},'PATCH');
        loadProfiles();if(currentDialog(token))await openProfile(p.id,true,days);
      },()=>openProfile(p.id,true,days));
  }
  function resetPassword(p,days){
    formInModal('Сбросить пароль',`<p>Логин и статистика останутся прежними. Активные сессии ученика завершатся.</p>
      <label class="t-field">Логин<input value="${esc(p.login)}" readonly></label>
      <label class="t-field">Новый пароль<input name="password" type="password" minlength="8" maxlength="128" required autocomplete="new-password"></label>
      <label class="t-field">Повторите пароль<input name="again" type="password" minlength="8" maxlength="128" required autocomplete="new-password"></label>`,'Сохранить новый пароль',
      async(f,token)=>{
        if(f.password!==f.again)throw Error('Пароли не совпадают.');
        await action('/api/v2/teacher/profiles/'+p.id+'/credentials',{login:p.login,password:f.password});
        if(currentDialog(token))showDialog('Пароль изменён',empty('Новый пароль сохранён','Старые сессии ученика завершены.')+'<button type="button" class="t-button t-subtle" id="back-pw">К профилю</button>');
        if($('back-pw'))$('back-pw').onclick=()=>openProfile(p.id,true,days);
      },()=>openProfile(p.id,true,days));
  }
  function deleteProfile(p){
    formInModal('Удалить профиль',`<p><b>${esc(name(p))}</b>: попытки, план и записи экзаменов этого аккаунта будут удалены.</p>`,'Удалить профиль',
      async(_,token)=>{
        await api('/api/admin/students/'+p.id,{method:'DELETE'});
        if(currentDialog(token))modal.close();
        loadProfiles();
      },()=>openProfile(p.id,true));
    $('teacher-modal-form').querySelector('[type=submit]').className='t-button t-danger';
  }

  function showPreferences(){
    $('pref-name').value=prefs.display_name;$('pref-period').value=String(prefs.period);
    $('pref-provider').value=prefs.preferred_provider;$('pref-model').value=prefs.preferred_model;
    feedback($('pref-result'),'');
  }
  $('teacher-settings-form').onsubmit=async e=>{
    e.preventDefault(); const choice=e.submitter||e.target.querySelector('[type=submit]');choice.disabled=true;feedback($('pref-result'),'');
    try{
      prefs=await action('/api/v2/teacher/settings',{display_name:$('pref-name').value,period:Number($('pref-period').value),
        preferred_provider:$('pref-provider').value,preferred_model:$('pref-model').value.trim()},'PATCH');
      filters.days=prefs.period;remember();applyPreferences(prefs,false);showPreferences();
      feedback($('pref-result'),'Настройки сохранены.','ok');
    }catch(e){feedback($('pref-result'),e.message,'error');}
    finally{choice.disabled=false;}
  };
  $('settings-ai').onclick=()=>window.showAISettings?.();
  $('settings-theme').onclick=()=>$('theme-open').click();
  $('change-teacher-password').onclick=()=>formInModal('Сменить пароль учителя',`
    <label class="t-field">Текущий пароль<input name="old" type="password" required autocomplete="current-password"></label>
    <label class="t-field">Новый пароль<input name="new" type="password" required minlength="8" maxlength="128" autocomplete="new-password"></label>
    <label class="t-field">Повторите новый пароль<input name="repeat" type="password" required minlength="8" maxlength="128" autocomplete="new-password"></label>
    <p>После сохранения войдите заново с новым паролем.</p>`,'Сменить пароль',async f=>{
      if(f.new!==f.repeat)throw Error('Пароли не совпадают.');
      await action('/api/v2/teacher/password',{old:f.old,new:f.new});
      showLogin('Пароль изменён. Войдите снова.');feedback($('err'),'Пароль изменён. Войдите снова.','ok');
    });

  function taskHTML(t,withAnswer=false){
    // html_display and solution are already sanitized and rewritten on the server.
    const options=(t.options||[]).length&&!(t.html_display||'').includes('oge-answer-options')?`<ol>${t.options.map(o=>'<li>'+esc(o.text??o)+'</li>').join('')}</ol>`:'';
    const raw=String(t.solution||'');
    const shown=t.solution_is_html?raw:esc(raw);
    const solutionLabel=t.verified_locally?'Проверенное решение':
      t.authored||t.reconstructed||raw.includes('Разбор подготовлен для платформы')?'Разбор платформы':'Решение из источника';
    return `<div class="t-stack"><div class="t-task-body">${t.html_display||esc(t.text||'')}</div>${options}
      ${t.prototype?'<p class="t-feedback" data-kind="error">Решение относится к прототипу. Сверяйте с фактическим условием.</p>':''}
      ${withAnswer&&t.teacher_answer?'<p><b>Эталон учителя:</b> '+esc(t.teacher_answer)+'</p>':''}
      ${withAnswer&&t.bank_answer&&!t.prototype?'<p><b>'+(t.verified_locally?'Проверенный ответ:':'Ответ из банка:')+'</b> '+esc(t.bank_answer)+'</p>':''}
      ${shown?`<details class="t-disclosure"><summary>${solutionLabel}</summary><div class="t-task-body">${shown}</div></details>`:''}</div>`;
  }
  async function openTask(qid){
    const {body,token}=showDialog('Задание · '+qid,loading('Открываем условие…'));
    try{
      const t=await api('/api/v2/teacher/task/'+encodeURIComponent(qid));
      if(currentDialog(token)){body.innerHTML=taskHTML(t,true);window.typesetTaskMath?.(body);}
    }catch(e){if(currentDialog(token))body.innerHTML=empty('Задание не открыто',e.message);}
  }
  document.querySelectorAll('[data-icon]').forEach(e=>{e.innerHTML=icon(e.dataset.icon);});
  document.addEventListener('DOMContentLoaded',async()=>{
    try{
      const who=await api('/api/v2/session');
      if(who.role==='teacher')await enter();
      else if(who.role==='student')location.replace('/');
      else showLogin();
    }catch(e){showLogin(e.message);}
  });
})();
