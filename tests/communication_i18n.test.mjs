import test from 'node:test';
import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {STRINGS,t as uiText,getLanguage,setLanguage} from '../slbridge/animation/web/communication/i18n.mjs';

const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('every dictionary entry provides non-empty zh, en and pt text',()=>{
  const keys=Object.keys(STRINGS);
  assert.ok(keys.length>200,'dictionary should cover the product UI');
  for(const key of keys){
    for(const code of ['zh','en','pt']){
      assert.equal(typeof STRINGS[key][code],'string',key+' '+code);
      assert.ok(STRINGS[key][code].trim(),key+' '+code+' empty');
    }
  }
});

test('t interpolates named placeholders',()=>{
  try{
    setLanguage('zh');
    assert.equal(uiText('m.region.confirmed',{w:640,h:480}),'选区已确认 · 640 × 480');
    setLanguage('en');
    assert.equal(uiText('m.region.confirmed',{w:640,h:480}),'Region confirmed · 640 × 480');
    setLanguage('pt');
    assert.equal(uiText('m.region.confirmed',{w:640,h:480}),'Região confirmada · 640 × 480');
  }finally{setLanguage('zh');}
});

async function harness({stored=null}={}){
  const elements=new Map(),handlers={},storage=new Map();
  const context={drawImage(){},clearRect(){},getImageData:()=>({data:new Uint8ClampedArray(32*24*4)})};
  class Element{
    constructor(){this.listeners={};this.dataset={};this.style={};this.children=[];this.value='';this.hidden=false;this.disabled=false;this.clientWidth=800;this.clientHeight=450;this.width=160;this.height=100;this.attributes={};}
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async fire(name,event={}){for(const fn of this.listeners[name]||[])await fn({preventDefault(){},...event});}
    setAttribute(name,value){this.attributes[name]=value;}getAttribute(name){return this.attributes[name];}
    removeAttribute(){}replaceChildren(...values){this.children=values;}append(...values){this.children.push(...values);}
    getContext(){return context;}captureStream(){return {getTracks:()=>[{stop(){}}]};}
    getBoundingClientRect(){return {x:0,y:0,left:0,top:0,width:800,height:450};}
    pause(){this.paused=true;}play(){this.paused=false;return Promise.resolve();}
    load(){}showModal(){}close(){}focus(){}
    click(){for(const fn of this.listeners.click||[])fn({preventDefault(){}});}
  }
  const el=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const staticNode=(id,key,zh)=>{const node=el(id);node.dataset.i18n=key;node.textContent=zh;return node;};
  staticNode('settings-open','c.settings','设置');
  staticNode('history-empty-line','m.history.empty1','识别完成的片段会按顺序保留。');
  const video=el('meeting-video');Object.assign(video,{videoWidth:640,videoHeight:480,currentTime:0,readyState:4});
  el('sign-language').value='csl';el('segment-mode').value='interval';
  const documentShim={hidden:false,getElementById:el,querySelector:el,createElement:()=>new Element(),
    addEventListener:(name,fn)=>handlers['document:'+name]=fn,
    querySelectorAll:selector=>selector==='[data-i18n]'?[...elements.values()].filter(node=>node.dataset.i18n):[],
    documentElement:{setAttribute(){},dataset:{}},title:''};
  if(stored)storage.set('bridge-language',stored);
  const replacements={document:documentShim,
    window:{addEventListener:(name,fn)=>handlers[name]=fn},navigator:{mediaDevices:{}},crypto:webcrypto,
    localStorage:{getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},
    ResizeObserver:class{observe(){}},requestAnimationFrame:fn=>1,cancelAnimationFrame(){},
    fetch:async()=>({ok:true,json:async()=>({ready:true,languages:[{id:'csl',ready:true,label:'中国手语',scope:'句子识别'}]})})};
  const saved=Object.keys(replacements).map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]);
  for(const [key,value] of Object.entries(replacements))Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});
  await import('../slbridge/animation/web/communication/meeting-app.js?i18n='+Math.random());await tick();
  return {el,storage,language:getLanguage(),
    cleanup(){handlers.pagehide?.();setLanguage('zh');
      for(const [key,descriptor] of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}}};
}

test('the language menu switches static and dynamic UI text in real time and persists the choice',async()=>{
  const page=await harness();
  try{
    assert.equal(page.language,'zh');
    assert.equal(page.el('settings-open').textContent,'设置');
    assert.match(page.el('caption-state').textContent,/等待开始/);
    assert.match(page.el('queue-status').textContent,/字幕在每段识别完成后追加/);
    assert.equal(page.el('language-toggle').textContent,'中文');
    assert.equal(page.el('language-option-zh').attributes['aria-checked'],'true');
    assert.equal(page.el('language-option-pt').attributes['aria-checked'],'false');

    page.el('language-option-en').click();
    assert.equal(getLanguage(),'en');
    assert.equal(page.el('language-toggle').textContent,'English');
    assert.equal(page.el('language-option-en').attributes['aria-checked'],'true');
    assert.equal(page.el('settings-open').textContent,'Settings');
    assert.equal(page.el('history-empty-line').textContent,'Recognized clips are kept in order.');
    assert.match(page.el('queue-status').textContent,/^Captions are appended/);
    assert.match(page.el('caption-state').textContent,/Waiting to start/);
    assert.equal(page.storage.get('bridge-language'),'en');

    page.el('language-option-pt').click();
    assert.equal(getLanguage(),'pt');
    assert.equal(page.el('language-toggle').textContent,'Português');
    assert.equal(page.el('language-option-pt').attributes['aria-checked'],'true');
    assert.equal(page.el('settings-open').textContent,'Configurações');
    assert.equal(page.el('history-empty-line').textContent,'Clipes reconhecidos são mantidos em ordem.');
    assert.match(page.el('queue-status').textContent,/^As legendas são adicionadas/);
    assert.match(page.el('caption-state').textContent,/Aguardando início/);
    assert.equal(page.storage.get('bridge-language'),'pt');

    page.el('language-option-zh').click();
    assert.equal(getLanguage(),'zh');
    assert.equal(page.el('settings-open').textContent,'设置');
    assert.match(page.el('queue-status').textContent,/字幕在每段识别完成后追加/);
  }finally{page.cleanup();}
});

test('a stored Portuguese preference is applied when the page loads',async()=>{
  const page=await harness({stored:'pt'});
  try{
    assert.equal(page.language,'pt');
    assert.equal(page.el('language-toggle').textContent,'Português');
    assert.equal(page.el('settings-open').textContent,'Configurações');
    assert.equal(page.el('history-empty-line').textContent,'Clipes reconhecidos são mantidos em ordem.');
    assert.match(page.el('caption-state').textContent,/Aguardando início/);
  }finally{page.cleanup();}
});
