/* Authenticated provider selector shared by the two local roles. */
(() => {
  const badge = document.getElementById('model-badge');
  let generation = 0;
  async function request(url, body) {
    let response;
    try {
      response = await fetch(url, {
        method: body === undefined ? 'GET' : 'POST',
        headers: {'Content-Type':'application/json'},
        cache:'no-store', body:body === undefined ? undefined : JSON.stringify(body),
        ...(body===undefined&&typeof AbortSignal.timeout==='function'?{signal:AbortSignal.timeout(9000)}:{})
      });
    } catch (e) {
      if(e.name==='TimeoutError')throw Error('Не удалось получить статус ИИ за 9 секунд. Проверьте состояние сервера и повторите.');
      throw Error('Сайт не отвечает. Проверьте, запущен ли сервер, и попробуйте снова.');
    }
    const data = await response.json().catch(()=>({}));
    if (!response.ok) {
      const problem=data.detail;
      const fallback=response.status===401?'Сессия истекла. Войдите заново.':
        response.status===423?'ИИ недоступен во время экзамена.':'Не удалось выполнить запрос. Попробуйте ещё раз.';
      const error = Error(problem?.message || (typeof problem === 'string' ? problem : fallback));
      error.models = Array.isArray(problem?.models)?problem.models:[];
      throw error;
    }
    return data;
  }

  function paint(state) {
    const gemini = state.provider === 'Gemini' && state.available;
    badge.className = 'model-badge model-settings-button ' + (state.available ? 'local' : 'off');
    const label=gemini?'Gemini':(state.model?.toLowerCase().startsWith('qwen')?'Qwen':'Ollama');
    badge.textContent=state.available?'✦ '+label+' · '+state.model:'✦ Подключить ИИ';
    badge.setAttribute('aria-label',state.available?'Настройки ИИ: '+label+' · '+state.model:'Подключить ИИ');
    badge.title=state.available?'Настройки ИИ: '+label+' · '+state.model:'Настройки ИИ';
    badge.hidden=false;
    return state;
  }

  async function refresh(reportError=false) {
    if(!badge||document.getElementById('app')?.style.display==='none')return;
    const ticket = ++generation;
    try {
      const state = await request('/api/v2/status');
      if (ticket === generation) paint(state);
      return state;
    } catch (e) {
      if (ticket === generation) {
        badge.hidden=false;
        badge.textContent='✦ Настройки ИИ';
        badge.title=e.message;
      }
      if(reportError)throw e;
    }
  }

  async function open() {
    if (document.getElementById('ai-settings-dialog')) return;
    const previous=document.activeElement;
    const d = document.createElement('dialog');
    d.id='ai-settings-dialog';
    d.className='theme-dialog connection-dialog';
    d.setAttribute('aria-labelledby','ai-title');
    d.innerHTML=`<div class="dialog-heading"><div><div class="section-kicker">ИИ-ПОМОЩНИК</div>
      <h2 id="ai-title">Подключение ИИ</h2></div>
      <button id="ai-close" type="button" class="btn gray" aria-label="Закрыть">×</button></div>
      <div id="ai-details"></div><p class="connection-state" role="status">Получаем статус…</p>`;
    document.body.append(d);
    const details = d.querySelector('#ai-details'), message = d.querySelector('[role=status]');
    d.querySelector('#ai-close').onclick=()=>d.close();
    let mutation=false;
    const setMutation=busy=>{
      mutation=busy;
      d.setAttribute('aria-busy',String(busy));
      d.querySelectorAll('#ai-close,#use-gemini,#use-local').forEach(button=>button.disabled=busy);
    };
    d.addEventListener('cancel',e=>{if(mutation)e.preventDefault();});
    d.addEventListener('close',()=>{
      details.replaceChildren();d.remove();
      if(previous instanceof HTMLElement&&previous.isConnected&&previous.getClientRects().length)previous.focus({preventScroll:true});
    });
    d.showModal();
    let state, failure;
    try { state=await refresh(true); } catch(e) { failure=e.message; }
    if (!d.open) return;
    if (!state) {
      message.textContent=failure||'Войдите на сайт и откройте настройки снова.';
      const retry=document.createElement('button');retry.type='button';retry.className='btn gray';retry.textContent='Проверить снова';
      retry.onclick=()=>{d.addEventListener('close',()=>open(),{once:true});d.close();};details.append(retry);return;
    }
    const preferred=window.ogeAIPreference;
    details.innerHTML=`<label>Gemini<select id="cloud-model"><option value="">Автоматически</option><option>gemini-flash-lite-latest</option><option>gemini-flash-latest</option><option>gemini-2.5-flash</option></select></label><button class="btn" type="button" id="cloud-default">Использовать Gemini</button><section id="provider-local">
        <label for="local-model">Установленные модели с поддержкой изображений</label>
        <select id="local-model"></select>
        <div class="v2-actions"><button type="button" class="btn" id="local-use" disabled>Выбрать</button>
        <button type="button" class="btn gray" id="ai-refresh">Обновить список</button></div>
        <p class="connection-note" id="local-note"></p>
      </section>`;
    const get=id=>d.querySelector('#'+id);
    const local=get('provider-local'),pick=get('local-model');
    function report(text,ok=false){
      message.hidden=!text;
      message.dataset.ready=String(ok);
      message.dataset.pending=String(mutation&&/…$/.test(text));
      message.textContent=text;
    }
    function initial(){
      report(state.available?'Активная модель: '+state.provider+' · '+state.model:'',state.available);
    }
    let listGeneration=0;
    async function showLocal(){
      const token=++listGeneration;
      get('ai-refresh').disabled=true;pick.disabled=true;
      pick.replaceChildren(new Option('Загрузка…',''));
      get('local-use').disabled=true;
      try{
        const models=(await request('/api/v2/ai/local-models')).models;
        if(token!==listGeneration||!d.open)return;
        pick.replaceChildren(...models.map(n=>new Option(n,n)));
        if(!models.length)pick.add(new Option('Нет доступных моделей',''));
        if(preferred?.provider==='Ollama'&&models.includes(preferred.model))pick.value=preferred.model;
        else if(models.includes(state.model)) pick.value=state.model;
        get('local-use').disabled=!models.length;
        get('local-note').textContent=models.length?
          'Задачи и данные обрабатываются локально на сервере.' :
          'Запустите Ollama, скачайте qwen3-vl:8b-instruct и обновите список. Команда для терминала — ollama pull qwen3-vl:8b-instruct.';
      }catch(e){if(token===listGeneration&&!local.hidden)report(e.message);}
      finally{if(token===listGeneration){get('ai-refresh').disabled=false;pick.disabled=false;}}
    }
    get('ai-refresh').onclick=showLocal;
    get('local-use').onclick=async()=>{
      if(!pick.value||mutation)return;
      setMutation(true);get('local-use').disabled=get('ai-refresh').disabled=pick.disabled=true;
      report('Проверяем локальную модель…');
      try{
        const result=await request('/api/v2/ai/local-model',{model:pick.value});
        ++generation;paint(result);
        if(d.open)d.close();
      }catch(e){report(e.message);}
      finally{setMutation(false);get('local-use').disabled=get('ai-refresh').disabled=pick.disabled=false;}
    };
    if(state.provider==='Gemini'&&!state.automatic)get('cloud-model').value=state.model;
    get('cloud-default').onclick=async()=>{
      if(mutation)return;
      setMutation(true);get('cloud-default').disabled=true;report('Выбираем модель…');
      try{paint(await request('/api/v2/ai/cloud',{model:get('cloud-model').value}));d.close()}
      catch(e){report(e.message)}
      finally{setMutation(false);get('cloud-default').disabled=false}
    };
    initial();
    showLocal();
  }
  window.showAISettings=open;
  window.ogeAIStatus=refresh;
  if(badge){badge.hidden=true;badge.onclick=open;}
})();
