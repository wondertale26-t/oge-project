/* Inline tutor formatting. The model never supplies HTML or a URL. */
(() => {
  const pattern=/\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)|\$\$[\s\S]*?\$\$|\$[^$\n]{1,1400}\$|\*\*[^*\n]{1,1600}\*\*|__[^_\n]{1,1600}__|`[^`\n]{1,1000}`|\*[^*\n]{1,500}\*/g;
  function inline(parent, value) {
    let pos=0;
    for(const m of value.matchAll(pattern)){
      if(m.index>pos)parent.append(value.slice(pos,m.index));
      const token=m[0];
      if(token[0]==='\\'||token[0]==='$'){
        parent.append(token);
      }else{
        const strong=token.startsWith('**')||token.startsWith('__');
        const el=document.createElement(strong?'strong':token[0]==='`'?'code':'em');
        el.textContent=token.slice(strong?2:1,strong?-2:-1);
        parent.append(el);
      }
      pos=m.index+token.length;
    }
    if(pos<value.length)parent.append(value.slice(pos));
  }
  window.formatMath=(element,source=element?.textContent)=>{
    if(!element)return;
    const raw=String(source??'').replace(/\r/g,'').trim();
    element.replaceChildren();
    element.classList.add('formatted-reply');
    const lines=raw.split('\n');
    let display='';
    for(let i=0;i<lines.length;i++){
      let line=lines[i];
      if(display){
        display+='\n'+line;
        if(!/\\\]|\$\$/.test(line)&&i<lines.length-1)continue;
        line=display;display='';
      }else if(i<lines.length-1 && ((line.includes('\\[')&&!line.includes('\\]'))||(line.match(/\$\$/g)||[]).length===1)){
        display=line;continue;
      }
      if(!line.trim())continue;
      const row=document.createElement('div');
      if(/^#{1,4}\s/.test(line)){row.className='reply-heading';line=line.replace(/^#{1,4}\s+/,'');}
      if(/^\s*[-+*]\s/.test(line)){row.className='reply-bullet';line=line.replace(/^\s*[-+*]\s+/,'');}
      if(/^(?:\*\*)?Ответ\s*:/i.test(line))row.classList.add('reply-result');
      inline(row,line);
      element.append(row);
    }
    if(window.renderMathInElement){
      try{
        window.renderMathInElement(element,{delimiters:[
          {left:'\\[',right:'\\]',display:true},{left:'\\(',right:'\\)',display:false},
          {left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}],
          throwOnError:false,trust:false,maxExpand:100,maxSize:12,strict:'ignore'});
      }catch{ /* Readable source text remains visible. */ }
    }
  };
})();
