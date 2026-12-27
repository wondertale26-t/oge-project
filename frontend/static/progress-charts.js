/* Daily preparation charts from the server's assessed attempts. No network or vendor chart library. */
window.ProgressCharts=(()=>{
  const DAY=86400000, UA='ru-RU', OPTIONS=[7,14,28,84];
  const dateShort=new Intl.DateTimeFormat(UA,{day:'2-digit',month:'2-digit',timeZone:'UTC'});
  const dateLong=new Intl.DateTimeFormat(UA,{day:'numeric',month:'long',timeZone:'UTC'});
  const dateRange=new Intl.DateTimeFormat(UA,{day:'numeric',month:'short',timeZone:'UTC'});
  const dateFor=key=>new Date(key+'T00:00:00Z');
  const iso=ts=>new Date(ts).toISOString().slice(0,10);
  const number=new Intl.NumberFormat(UA);
  const integer=(n,max=1e8)=>Number.isSafeInteger(n)&&n>=0 ? Math.min(n,max) : 0;
  let period=14;
  let mounted=null;
  let observer=null;
  const sum=rows=>rows.reduce((a,b)=>{a.attempts+=b.attempts;a.correct+=b.correct;return a;},{attempts:0,correct:0});
  const percent=(correct,attempts)=>attempts?Math.round(100*correct/attempts):null;
  const showPercent=value=>value===null?'—':value+'%';
  const signed=x=>(x>0?'+':x<0?'−':'')+Math.abs(x);
  function timeRows(raw) {
    const rows=new Map();
    for(const entry of raw??[]) {
      const key=entry?.day??entry?.date;
      if(typeof key!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(key)||!Number.isFinite(dateFor(key).valueOf()))continue;
      const attempts=integer(entry.attempts??entry.total);
      rows.set(key,{attempts,correct:Math.min(attempts,integer(entry.correct))});
    }
    return rows;
  }
  function model(entries,days) {
    const end=dateFor(iso(Date.now())).valueOf();
    const entriesTo=(tail,count)=>Array.from({length:count},(_,i)=>{
      const start=iso(tail-(count-1-i)*DAY);
      const scores=entries.get(start)||{attempts:0,correct:0};
      return {start,end:start,...scores};
    });
    let groups=entriesTo(end,days);
    const total=sum(groups), active=groups.filter(r=>r.attempts).length;
    const before=days<=28?sum(entriesTo(end-days*DAY,days)):null;
    const accuracy=percent(total.correct,total.attempts);
    const previous=before?percent(before.correct,before.attempts):null;
    if(days===84) {
      const daily=groups;
      groups=Array.from({length:12},(_,i)=>{
        const rs=daily.slice(i*7,i*7+7);
        return {start:rs[0].start,end:rs[6].end,...sum(rs)};
      });
    }
    return {groups,total,active,accuracy,previous,diff:accuracy!==null&&previous!==null?accuracy-previous:null};
  }
  function draw(rows,kind,width,selected) {
    const margin={left:width<360?36:45,right:11,top:15,bottom:29};
    const h=184, bw=width-margin.left-margin.right, bh=h-margin.top-margin.bottom;
    const isAccuracy=kind==='accuracy';
    const maxObserved=Math.max(1,...rows.map(r=>r.attempts));
    const max=isAccuracy?100:Math.max(4,4*Math.ceil(maxObserved/4));
    const step=bw/rows.length, x=i=>margin.left+(i+.5)*step, y=v=>margin.top+bh*(1-v/max);
    const f=n=>n.toFixed(2);
    const selection=selected>=0 ? `<rect class="pd-selected" x="${f(x(selected)-step/2)}" y="${margin.top}" width="${f(step)}" height="${bh}" rx="5"/>`:'';
    const grid=Array.from({length:5},(_,i)=>{
      const v=i*max/4, py=y(v);
      return `<line class="pd-gridline" x1="${margin.left}" x2="${width-margin.right}" y1="${f(py)}" y2="${f(py)}"/><text class="pd-axis" x="${margin.left-7}" y="${f(py+3.5)}" text-anchor="end">${number.format(v)}${isAccuracy?'%':''}</text>`;
    }).join('');
    const ticks=Math.min(rows.length,width<340?4:width<490?5:7);
    const indices=[...new Set(Array.from({length:ticks},(_,i)=>Math.round(i*(rows.length-1)/Math.max(1,ticks-1))))];
    const labels=indices.map((i,idx)=>{
      const anchor=idx===0?'start':idx===indices.length-1?'end':'middle';
      const px=idx===0?margin.left:idx===indices.length-1?width-margin.right:x(i);
      return `<text class="pd-axis" x="${f(px)}" y="${h-7}" text-anchor="${anchor}">${dateShort.format(dateFor(rows[i].start))}</text>`;
    }).join('');
    const line=()=>{
      let connected=false, d='';
      rows.forEach((r,i)=>{
        if(!r.attempts){connected=false;return;}
        d+=(connected?'L':'M')+f(x(i))+' '+f(y(100*r.correct/r.attempts))+' ';
        connected=true;
      });
      return `<path class="pd-accuracy-line" d="${d}"/>`+rows.map((r,i)=>r.attempts?`<circle class="pd-accuracy-point${i===selected?' pd-highlight':''}" cx="${f(x(i))}" cy="${f(y(100*r.correct/r.attempts))}" r="${i===selected?4:step<13?2:3}"/>`:'').join('');
    };
    const columns=()=>rows.map((r,i)=>{
      if(!r.attempts)return '';
      const w=Math.min(28,step*.6), px=x(i)-w/2, bottom=y(0);
      return `<rect class="pd-attempt-bar" x="${f(px)}" y="${f(y(r.attempts))}" width="${f(w)}" height="${f(bottom-y(r.attempts))}" rx="3"/>`
        +(r.correct?`<rect class="pd-correct-bar" x="${f(px)}" y="${f(y(r.correct))}" width="${f(w)}" height="${f(bottom-y(r.correct))}" rx="3"/>`:'');
    }).join('');
    // Hit areas are pointer shortcuts. A real labelled select and table expose the same data without a pointer.
    const areas=rows.map((_,i)=>`<rect class="pd-hit" data-day="${i}" x="${f(margin.left+i*step)}" y="${margin.top}" width="${f(step)}" height="${bh}"/>`).join('');
    return `<svg viewBox="0 0 ${width} ${h}" width="${width}" height="${h}" aria-hidden="true"><g>${selection}${grid}${labels}${isAccuracy?line():columns()}${areas}</g></svg>`;
  }
  const rowLabel=row=>row.start===row.end?dateLong.format(dateFor(row.start)):`${dateRange.format(dateFor(row.start))} – ${dateRange.format(dateFor(row.end))}`;
  function mount(el,raw,attemptsAll) {
    if(!el)return;
    observer?.disconnect();
    mounted=el;
    const entries=timeRows(raw);
    let state, selected=-1, select, readout, plots=[];
    function updatePlots() {
      if(mounted!==el||!el.isConnected||!state?.total.attempts)return;
      for(const chart of plots) {
        const w=Math.max(200, Math.floor(chart.clientWidth));
        const markup=draw(state.groups,chart.dataset.pdPlot,w,selected);
        if(chart.innerHTML!==markup)chart.innerHTML=markup;
      }
    }
    function selectDay(i) {
      if(!Number.isInteger(i)||i<0||i>=state.groups.length)return;
      selected=i;
      const row=state.groups[i];
      select.value=String(i);
      readout.textContent=row.attempts
        ? `${number.format(row.correct)} из ${number.format(row.attempts)} верно · ${showPercent(percent(row.correct,row.attempts))}`
        : 'Оценённых попыток нет';
      updatePlots();
    }
    function render() {
      state=model(entries,period);
      const {groups,total,active,accuracy,previous,diff}=state;
      const started=[...entries.values()].some(e=>e.attempts)||attemptsAll>0;
      const heading=`<div class="pd-head"><div class="pd-title"><span>МОЯ ПОДГОТОВКА</span><h2 id="pd-title">Динамика подготовки</h2><p>Попытки и точность за выбранный период</p></div><div class="pd-period no-print" role="group" aria-label="Период динамики">${OPTIONS.map(n=>`<button type="button" data-days="${n}" aria-pressed="${n===period}">${n===84?'12 нед.':n+' дн.'}</button>`).join('')}</div></div>`;
      const comparison=period===84?'Без сравнения: доступно 12 недель':diff===null?'Предыдущий период: нет данных':`К предыдущему периоду: ${signed(diff)} п. п. (было ${previous}%)`;
      const body=total.attempts?`
        <div class="pd-summary">
          <div class="pd-metric"><span>Точность</span><strong>${showPercent(accuracy)}</strong><small>${comparison}</small></div>
          <div class="pd-metric"><span>Оценено попыток</span><strong>${number.format(total.attempts)}</strong><small>Из них верно: ${number.format(total.correct)}</small></div>
          <div class="pd-metric"><span>Дней с попытками</span><strong>${active} <span>из ${period}</span></strong><small>Дни без работы не снижают точность</small></div>
        </div>
        <div class="pd-figures">
          <figure class="pd-figure">
            <figcaption><h3>Точность</h3><span>Доля верных среди оценённых попыток</span></figcaption>
            <div class="pd-plot" data-pd-plot="accuracy"></div>
            <p class="pd-foot"><i class="pd-dot pd-dot--accuracy"></i>Верно, % <span>Разрыв линии: не было оценённых попыток</span></p>
          </figure>
          <figure class="pd-figure">
            <figcaption><h3>Активность</h3><span>Сколько попыток оценено</span></figcaption>
            <div class="pd-plot" data-pd-plot="attempts"></div>
            <p class="pd-foot"><i class="pd-dot pd-dot--attempt"></i>Всего <i class="pd-dot pd-dot--correct"></i>Из них верно</p>
          </figure>
        </div>
        <div class="pd-controls no-print">
          <label for="pd-day">${period===84?'Неделя':'Дата'}</label><select id="pd-day">${groups.map((row,i)=>`<option value="${i}">${rowLabel(row)}</option>`).join('')}</select>
          <output id="pd-readout" for="pd-day" aria-live="polite"></output>
        </div>
        <details class="pd-details"><summary>Значения по ${period===84?'неделям':'дням'}</summary>
          <table><caption class="pd-sr">Результаты за выбранный период</caption><thead><tr><th scope="col">${period===84?'Неделя':'Дата'}</th><th scope="col">Попытки</th><th scope="col">Верно</th><th scope="col">Точность</th></tr></thead>
          <tbody>${groups.map(r=>`<tr><th scope="row">${rowLabel(r)}</th><td>${number.format(r.attempts)}</td><td>${number.format(r.correct)}</td><td>${showPercent(percent(r.correct,r.attempts))}</td></tr>`).join('')}</tbody></table>
        </details>
        <p class="pd-notes">Ответы наугад не входят в число верных. Попытки, ожидающие проверки, появятся после оценки.</p>
      `:`<div class="pd-empty" role="status"><div class="pd-empty-icon" aria-hidden="true">↗</div><div><h3>Нет оценённых попыток</h3><p>${started?'Выберите более длинный период или решите ещё одно задание.':'Решите задание и проверьте ответ. Здесь появятся история и точность.'}</p></div></div>`;
      el.innerHTML=heading+body;
      plots=Array.from(el.querySelectorAll('[data-pd-plot]'));
      observer?.disconnect();
      if(typeof ResizeObserver==='function') {
        observer=new ResizeObserver(updatePlots);
        for(const chart of plots)observer.observe(chart);
      }
      for(const button of el.querySelectorAll('[data-days]'))button.onclick=()=>{
        const value=Number(button.dataset.days);
        if(!OPTIONS.includes(value)||value===period)return;
        period=value;
        render();
        el.querySelector('[data-days="'+value+'"]')?.focus({preventScroll:true});
      };
      if(!total.attempts)return;
      select=el.querySelector('#pd-day');readout=el.querySelector('#pd-readout');
      select.onchange=()=>selectDay(Number(select.value));
      for(const chart of plots)chart.onclick=ev=>{
        const i=ev.target?.getAttribute('data-day');
        if(i!==null&&i!==undefined)selectDay(Number(i));
      };
      selected=groups.findLastIndex(r=>r.attempts);
      selectDay(selected);
    }
    render();
  }
  const printCSS=`
    .progress-dynamics { padding:10px; border:1px solid #bbb; margin:10px 0; break-inside:avoid; }
    .pd-title span,.pd-title p,.pd-notes,.pd-foot,.pd-metric span,.pd-metric small{color:#444}
    .pd-title h2,.pd-figure h3{margin:4px 0}.pd-summary,.pd-figures{display:flex;gap:12px}
    .pd-metric,.pd-figure{flex:1;min-width:0;margin:6px 0}.pd-metric>*{display:block}
    .pd-plot svg{display:block;width:100%;height:auto}.pd-gridline{stroke:#ddd}
    .pd-axis{fill:#444;font:10px sans-serif}.pd-selected{fill:#f1eef9}
    .pd-accuracy-line{fill:none;stroke:#5943b8;stroke-width:2}.pd-accuracy-point{fill:#5943b8}
    .pd-attempt-bar{fill:#c7c0ef}.pd-correct-bar{fill:#168370}.pd-hit{fill:transparent}
    .pd-details:not([open]){display:none}.pd-details table{width:100%;border-collapse:collapse}
    .pd-details th,.pd-details td{border-bottom:1px solid #ddd;padding:3px;text-align:left}
    .pd-sr{position:absolute;width:1px;height:1px;padding:0;overflow:hidden;clip-path:inset(50%)}`;
  return Object.freeze({mount,printCSS});
})();
