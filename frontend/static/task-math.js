/* Typeset only trusted local delimiters in task content. Never render dollars as math. */
(() => {
  const TARGETS='.task-text,.solution-box,.exam-solution,.options,.t-task-body';
  const INNER='.katex,.katex-display,script,noscript,style,textarea,pre,code';
  function typeset(element) {
    if (!(element instanceof HTMLElement) || element.closest(INNER)) return;
    for(const table of element.querySelectorAll('table')){
      if(table.parentElement.classList.contains('table-scroll'))continue;
      const frame=document.createElement('div');
      frame.className='table-scroll';
      frame.setAttribute('role','region');
      frame.setAttribute('aria-label','Таблица задания');
      frame.tabIndex=0;
      table.before(frame);frame.append(table);
    }
    if(!window.renderMathInElement || !/\\[([]/.test(element.textContent))return;
    window.renderMathInElement(element, {
      delimiters:[
        {left:'\\(',right:'\\)',display:false},
        {left:'\\[',right:'\\]',display:true}
      ],
      throwOnError:false, trust:false, maxExpand:1000, maxSize:12,
      ignoredClasses:['katex','katex-display'],
    });
  }
  window.typesetTaskMath=typeset;
  const roots=['tasks-list','variant-wrap','source-preview'].map(id=>document.getElementById(id)).filter(Boolean);
  for(const root of roots){
    const flush=new Set();
    function collect(node){
      const el=node.nodeType===1?node:node.parentElement;
      if(!(el instanceof HTMLElement)||el.closest(INNER))return;
      const owner=el.closest(TARGETS);
      if(owner&&root.contains(owner))flush.add(owner);
      else for(const child of el.querySelectorAll(TARGETS))flush.add(child);
    }
    const observer=new MutationObserver(records=>{
      for(const entry of records)for(const child of entry.addedNodes)collect(child);
      for(const el of flush)if(el.isConnected)typeset(el);
      flush.clear();
    });
    observer.observe(root,{childList:true,subtree:true});
    collect(root);
    for(const el of flush)typeset(el);
    flush.clear();
  }
})();
