$('subject').onchange=()=>{
  exitPractice(false);
  selectedZone=null;renderTree();resetContent();
};
async function loadHomework(){
  const target=$('my-work');
  try{
    const rows=await api2('/api/v2/homework');
    target.replaceChildren(...rows.map(r=>{
      const b=document.createElement('button');b.type='button';b.className='btn gray';
      b.textContent=r.title+' · '+r.done+'/'+r.title.split(' · ').length;
      b.onclick=async()=>{try{VARIANT=await api2('/api/v2/variants/'+r.code);practiceVariant()}catch(e){alert(e.message)}};
      return b;
    }));
    if(!rows.length)target.textContent='Пока нет назначенных заданий.';
  }catch(e){target.textContent=e.message}
}
$('work-refresh').onclick=loadHomework;
