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
};
const frames={a:null,b:null};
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

function swapLoaded(target){
  const view=pending;
  if(!view||!target)return;
  const previous=frames[active];
  active=target===frames.b?'b':'a';
  shown=view;pending=null;
  try{target.classList.remove('entering');}catch{/* classList unavailable in shims */}
  pushLanguage(target);
  clearTimeout(hideTimer);
  hideTimer=setTimeout(()=>{try{if(previous!==target)previous.hidden=true;}catch{/* gone */}},220);
}

function switchView(name,navigate=true){
  if(!VIEWS[name])name='meeting';
  if(name===shown&&!pending)return;
  pending=name;
  if(navigate&&typeof location!=='undefined')location.hash='#/'+name;
  applyChrome(name);
  const target=frames[other(active)];
  try{target.classList.add('entering');}catch{/* classList unavailable in shims */}
  target.hidden=false;
  target.onload=()=>swapLoaded(target);
  target.src=VIEWS[name].url;
}

function boot(name){
  pending=name;applyChrome(name);
  const target=frames.a;
  try{target.classList.add('entering');}catch{/* classList unavailable in shims */}
  target.onload=()=>swapLoaded(target);
  target.src=VIEWS[name].url;
}

for(const link of navLinks())link.addEventListener('click',event=>{event.preventDefault();switchView(link.dataset.viewLink);});
if(typeof window!=='undefined')window.addEventListener('hashchange',()=>{
  switchView((typeof location!=='undefined'?location.hash:'').replace(/^#\//,'')||'meeting',false);
});
if(typeof window!=='undefined')window.addEventListener('message',event=>{
  if(event.data?.type!=='bridge-connection')return;
  if(frames[active]&&event.source!==frames[active].contentWindow)return;
  const connection=$('connection');
  if(connection){connection.textContent=event.data.text;connection.dataset.ready=event.data.ready;}
});
$('settings-open')?.addEventListener('click',()=>{
  try{frames[active]?.contentWindow?.postMessage({type:'bridge-open-settings'},'*');}catch{/* frame not ready */}
});
onChangeLanguage(()=>{applyChrome(pending||shown);pushLanguage(frames.a);pushLanguage(frames.b);});

frames.a=$('frame-a');frames.b=$('frame-b');
initLanguage({docTitleKey:'m.docTitle'});
boot((typeof location!=='undefined'?location.hash:'').replace(/^#\//,'')||'meeting');
