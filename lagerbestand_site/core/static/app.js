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
