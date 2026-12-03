// Fixed shell around the product pages: navigation swaps between two stacked
// iframes, keeping the previous view visible until the next one finishes
// loading, so switching never flashes. The child pages mirror their connection
// state via embed.mjs postMessage and follow language changes initiated here.
import {t,getLanguage,onChangeLanguage,initLanguage} from './i18n.mjs';

const $=id=>document.getElementById(id);
const VIEWS={
  meeting:{url:'/communicate/meeting.html?embed=1',titleKey:'m.docTitle',navKey:'c.nav.meeting',settings:true},
  realtime:{url:'/communicate/realtime.html?embed=1',titleKey:'r.docTitle',navKey:'c.nav.realtime',settings:false},
  assist:{url:'/communicate/assist.html?embed=1',titleKey:'a.docTitle',navKey:'c.nav.assist',settings:true},
  review:{url:'/communicate/review.html?embed=1',titleKey:'rv.docTitle',navKey:'c.nav.review',settings:false},
  llm:{url:'/communicate/llm-settings.html?embed=1',titleKey:'l.docTitle',navKey:'c.nav.llm',settings:false},
};
const frames={a:null,b:null};
const defaultView='realtime';
const frameStatus=new WeakMap();
const viewFromHash=()=>{
  const name=typeof location!=='undefined'?location.hash.replace(/^#\//,''):'';
  return Object.hasOwn(VIEWS,name)?name:defaultView;
};
const navLinks=()=>(typeof document!=='undefined'&&typeof document.querySelectorAll==='function')
  ?[...document.querySelectorAll('nav a[data-view-link]')]:[];
let active='a',shown=null,pending=null,hideTimer=null;
const other=slot=>slot==='a'?'b':'a';

function applyChrome(name){
  if(!VIEWS[name]||typeof document==='undefined')return;
  const view=VIEWS[name];
  if(document.documentElement?.setAttribute)document.documentElement.dataset.i18nDocTitle=view.titleKey;
  if('title'in document)document.title=t(view.titleKey);
  for(const slot of ['a','b'])frames[slot]?.setAttribute('title',t(view.navKey));
  const settings=$('settings-open');
  if(settings)settings.hidden=!view.settings;
  for(const link of navLinks()){
    if(link.dataset.viewLink===name)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
}

function pushLanguage(frame){
  try{frame?.contentWindow?.postMessage({type:'bridge-language',language:getLanguage()},'*');}catch{/* frame not ready */}
}

function updateConnection(frame){
  const connection=$('connection');
  if(!connection)return;
  const value=frameStatus.get(frame);
  connection.textContent=value?.text||t('c.connection.connecting');
  connection.dataset.ready=value?.ready??'';
}

function unload(frame){
  frame.onload=null;
  frame.inert=true;
  frame.hidden=true;
  frame.src='about:blank';
  frameStatus.delete(frame);
}

function swapLoaded(request){
  if(pending!==request)return;
  const {target,name}=request;
  const previous=frames[active];
  active=target===frames.b?'b':'a';
  shown=name;pending=null;
  target.classList.remove('entering');
  target.inert=false;
  updateConnection(target);
  pushLanguage(target);
  if(previous!==target){
    previous.inert=true;
    hideTimer=setTimeout(()=>unload(previous),220);
  }
}

function switchView(name,navigate=true){
  if(navigate&&typeof location!=='undefined')location.hash='#/'+name;
  if(name===pending?.name||name===shown&&!pending)return;
  applyChrome(name);
  const target=shown?frames[other(active)]:frames.a;
  if(name===shown){
    pending=null;
    unload(target);
    return;
  }
  loadView(name,target);
}

function loadView(name,target){
  clearTimeout(hideTimer);
  const request={name,target};
  pending=request;
  frameStatus.delete(target);
  target.classList.add('entering');
  target.inert=true;
  target.hidden=false;
  target.onload=()=>swapLoaded(request);
  target.src=VIEWS[name].url;
}

for(const link of navLinks())link.addEventListener('click',event=>{
  if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  event.preventDefault();switchView(link.dataset.viewLink);
});
if(typeof window!=='undefined')window.addEventListener('hashchange',()=>switchView(viewFromHash(),false));
if(typeof window!=='undefined')window.addEventListener('message',event=>{
  if(event.data?.type!=='bridge-connection'||typeof event.data.text!=='string')return;
  if(event.origin&&event.origin!==location.origin)return;
  const frame=Object.values(frames).find(item=>item?.contentWindow===event.source);
  if(!frame)return;
  frameStatus.set(frame,event.data);
  if(frame===frames[active])updateConnection(frame);
});
$('settings-open')?.addEventListener('click',()=>{
  try{frames[active]?.contentWindow?.postMessage({type:'bridge-open-settings'},'*');}catch{/* frame not ready */}
});
onChangeLanguage(()=>{applyChrome(pending?.name||shown);pushLanguage(frames.a);pushLanguage(frames.b);});

frames.a=$('frame-a');frames.b=$('frame-b');
initLanguage({docTitleKey:'r.docTitle'});
switchView(viewFromHash(),false);
