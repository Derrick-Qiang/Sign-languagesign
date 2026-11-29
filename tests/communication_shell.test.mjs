import test from 'node:test';
import assert from 'node:assert/strict';
import {getLanguage,setLanguage} from '../slbridge/animation/web/communication/i18n.mjs';

const tick=()=>new Promise(resolve=>setImmediate(resolve));
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));

async function shellHarness({hash=''}={}){
  const elements=new Map(),handlers={},posted={a:[],b:[]};
  class Element{
    constructor(slot){
      this.slot=slot;this.listeners={};this.dataset={};this.style={};this.children=[];this.hidden=false;
      this.attributes={};this.src='';this.onload=null;
      this.classList={entering:false,add(name){this[name]=true;},remove(name){this[name]=false;},contains(name){return !!this[name];}};
      if(slot)this.contentWindow={postMessage(message){posted[slot].push(message);}};
    }
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async fire(name,event={}){for(const fn of this.listeners[name]||[])await fn({preventDefault(){},...event});}
    click(){for(const fn of this.listeners.click||[])fn({preventDefault(){}});}
    setAttribute(name,value){this.attributes[name]=value;this[name]=value;}
    getAttribute(name){return this.attributes[name];}
    removeAttribute(name){delete this.attributes[name];}
    loaded(){if(this.onload)this.onload();}
  }
  const el=id=>{if(!elements.has(id))elements.set(id,new Element(id==='frame-a'?'a':id==='frame-b'?'b':null));return elements.get(id);};
  el('frame-b').hidden=true;  // 与 shell.html 的初始 hidden 属性一致
  const navLink=view=>{const node=el('nav-'+view);node.dataset.viewLink=view;return node;};
  for(const view of ['meeting','realtime','assist','review'])navLink(view);
  const documentShim={getElementById:el,createElement:()=>new Element(null),
    querySelectorAll:selector=>selector==='nav a[data-view-link]'?['meeting','realtime','assist','review'].map(navLink)
      :selector==='[data-view-link]'?[]:[],
    documentElement:{setAttribute(){},dataset:{}},title:''};
  const locationShim={hash,origin:'http://127.0.0.1:8879'};
  const replacements={document:documentShim,location:locationShim,
    window:{addEventListener:(name,fn)=>handlers[name]=fn,contentWindow:null}};
  const saved=Object.keys(replacements).map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]);
  for(const [key,value] of Object.entries(replacements))Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});
  try{
    await import('../slbridge/animation/web/communication/shell.js?shell='+Math.random());await tick();
    return {el,posted,handlers,location:locationShim,
      fireWindow:(name,event)=>handlers[name]?.(event),
      cleanup(){setLanguage('zh');
        for(const [key,descriptor] of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}}};
  }finally{/* cleanup is returned to the test */}
}

test('the default landing opens realtime recognition and highlights its navigation link',async()=>{
  const shell=await shellHarness();
  try{
    assert.match(shell.el('frame-a').src,/realtime\.html\?embed=1$/);
    assert.equal(shell.el('frame-a').hidden,false);
    assert.equal(shell.el('frame-b').hidden,true);
    assert.equal(shell.el('nav-meeting').getAttribute('aria-current'),undefined);
    assert.equal(shell.el('nav-realtime').getAttribute('aria-current'),'page');
    assert.equal(shell.el('nav-assist').getAttribute('aria-current'),undefined);
    assert.equal(shell.el('settings-open').hidden,true);
    shell.el('frame-a').loaded();
    assert.equal(shell.el('nav-realtime').getAttribute('aria-current'),'page');
  }finally{shell.cleanup();}
});

test('switching navigation keeps the old view visible until the new frame loads, then unloads its capture',async()=>{
  const shell=await shellHarness({hash:'#/meeting'});
  try{
    shell.el('frame-a').loaded();
    await shell.el('nav-realtime').fire('click');
    assert.match(shell.el('frame-b').src,/realtime\.html\?embed=1$/);
    assert.equal(shell.el('frame-b').hidden,false);          // 新帧进入淡入层
    assert.equal(shell.el('frame-a').hidden,false);          // 旧帧仍可见 → 无闪烁
    assert.equal(shell.el('nav-realtime').getAttribute('aria-current'),'page');  // 导航即时反馈
    assert.equal(shell.el('nav-meeting').getAttribute('aria-current'),undefined);
    assert.equal(shell.el('settings-open').hidden,true);     // 实时字幕页无设置
    shell.el('frame-b').loaded();                            // 新页加载完成
    await sleep(320);                                        // 等待淡入后旧帧隐藏
    assert.equal(shell.el('frame-a').hidden,true);
    assert.equal(shell.el('frame-a').src,'about:blank');
    assert.equal(shell.el('frame-b').hidden,false);
    assert.ok(shell.posted.b.some(message=>message.type==='bridge-language'&&message.language===getLanguage()));

    await shell.el('nav-assist').fire('click');              // 再切一次走 A 缓冲
    assert.match(shell.el('frame-a').src,/assist\.html\?embed=1$/);
    shell.el('frame-a').loaded();
    await sleep(320);
    assert.equal(shell.el('frame-b').hidden,true);
  }finally{shell.cleanup();}
});

test('connection mirroring only accepts the active frame and language changes reach both frames',async()=>{
  const shell=await shellHarness({hash:'#/assist'});
  try{
    assert.match(shell.el('frame-a').src,/assist\.html\?embed=1$/);
    shell.el('frame-a').loaded();
    shell.fireWindow('message',{data:{type:'bridge-connection',text:'识别已连接',ready:'true'},source:shell.el('frame-b').contentWindow});
    assert.notEqual(shell.el('connection').textContent,'识别已连接');   // 非激活帧被忽略
    shell.fireWindow('message',{data:{type:'bridge-connection',text:'识别已连接',ready:'true'},source:shell.el('frame-a').contentWindow});
    assert.equal(shell.el('connection').textContent,'识别已连接');
    assert.equal(shell.el('connection').dataset.ready,'true');

    shell.el('language-option-en').click();
    assert.equal(getLanguage(),'en');
    assert.ok(shell.posted.a.some(message=>message.type==='bridge-language'&&message.language==='en'));
    assert.ok(shell.posted.b.some(message=>message.type==='bridge-language'&&message.language==='en'));
  }finally{shell.cleanup();}
});

test('the review view is reachable from the nav with the same buffered-frame switching',async()=>{
  const shell=await shellHarness();
  try{
    shell.el('frame-a').loaded();
    await shell.el('nav-review').fire('click');
    assert.match(shell.el('frame-b').src,/review\.html\?embed=1$/);
    assert.equal(shell.el('nav-review').getAttribute('aria-current'),'page');
    assert.equal(shell.el('settings-open').hidden,true);   // 核对页无设置项
    shell.el('frame-b').loaded();
    await sleep(320);
    assert.equal(shell.el('frame-a').hidden,true);
    // 深链 hash 直达
    const deep=await shellHarness({hash:'#/review'});
    try{
      assert.match(deep.el('frame-a').src,/review\.html\?embed=1$/);
      assert.equal(deep.el('nav-review').getAttribute('aria-current'),'page');
    }finally{deep.cleanup();}
  }finally{shell.cleanup();}
});
