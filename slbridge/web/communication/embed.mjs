// Runs inside the product pages when the shell (/communicate/) frames them:
// hides the page's own header and mirrors connection/language state with the shell.
// Guarded so Node test shims (whose window has no parent) skip it entirely.
import {setLanguage} from './i18n.mjs';

if(typeof window!=='undefined'&&window.parent&&window.parent!==window){
  try{document.documentElement.classList.add('embed');}catch{/* documentElement unavailable */}
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||!event.data)return;
    if(event.data.type==='bridge-language')setLanguage(event.data.language);
    if(event.data.type==='bridge-open-settings')document.getElementById('settings-open')?.click();
  });
  const connection=document.getElementById('connection');
  const report=()=>{try{window.parent.postMessage({type:'bridge-connection',text:connection.textContent,ready:connection.dataset.ready??''},'*');}catch{/* parent gone */}};
  if(connection&&typeof MutationObserver!=='undefined'){
    new MutationObserver(report).observe(connection,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:['data-ready']});
    report();
  }
}
