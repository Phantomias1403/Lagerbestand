const root=document.documentElement;
document.querySelector('#theme')?.addEventListener('click',()=>{
  root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';
  localStorage.setItem('preferred-theme',root.dataset.theme);
});
document.querySelectorAll('nav a').forEach(a=>{
  if(a.pathname===location.pathname && (a.search ? location.search.includes('mode=issues') : !location.search.includes('mode=issues'))) a.setAttribute('aria-current','page');
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape')document.querySelector('aside')?.classList.remove('open');
  if(e.key==='/'&&!e.target.matches('input,textarea,select')){
    e.preventDefault();document.querySelector('#quick')?.select();
  }
});
for(const select of document.querySelectorAll('select[data-value]'))select.value=select.dataset.value;
for(const form of document.forms){
  form.addEventListener('submit',e=>{
    const ask=e.submitter?.dataset.ask||form.dataset.ask;
    if(ask&&!confirm(ask)){e.preventDefault();return}
    if(form.querySelector('progress'))form.querySelector('progress').hidden=false;
  });
}
for(const progress of document.querySelectorAll('form progress')){
  const form=progress.closest('form');
  form.addEventListener('submit',e=>{
    if(e.defaultPrevented||!window.crypto?.randomUUID)return;
    const token=crypto.randomUUID();
    const id=document.createElement('input');
    id.type='hidden';id.name='progress_id';id.value=token;form.append(id);
    const output=document.createElement('output');
    output.textContent='Verarbeitung läuft …';progress.after(output);
    const poll=setInterval(async()=>{
      try{
        const r=await fetch('/imports/progress/?progress_id='+token);
        if(!r.ok)return clearInterval(poll);
        const {stage,count}=await r.json();
        if(stage)output.textContent=stage+' · '+count;
      }catch{clearInterval(poll)}
    },900);
  });
}

const countLines = document.querySelector('#count-lines');
if (countLines) {
  countLines.addEventListener('input', () => {
    const dirty = [...countLines.querySelectorAll('input[type=number]')]
      .some(input => input.value !== input.defaultValue || !input.validity.valid);
    for (const button of document.querySelectorAll('[data-count-action] button')) {
      button.disabled = dirty;
      button.title = dirty ? 'Änderungen zuerst speichern' : '';
    }
  });
}
