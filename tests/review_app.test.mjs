// 人工核对页前端行为测试（Node DOM shim，仿 communication_shell.test.mjs 范式）。
import test from 'node:test';
import assert from 'node:assert/strict';
import {setLanguage, getLanguage} from '../slbridge/animation/web/communication/i18n.mjs';

const tick=()=>new Promise(resolve=>setImmediate(resolve));
const MP4='data:video/mp4;base64,';

const CATALOG={enabled:true,datasets:[
  {key:'candidates',available:true,reason:null,counts:{groups:1,items:2}},
  {key:'train',available:true,reason:null,counts:{groups:1,items:1}},
  {key:'avatar100',available:false,reason:'missing_artifacts',counts:{groups:0,items:0}},
  {key:'compare30',available:false,reason:'missing_artifacts',counts:{groups:0,items:0}}]};

const CANDIDATE_ITEMS={key:'candidates',groups:[{id:'S000001',title:'你好。',all_exact:false,items:[
  {id:'S000001_P0000_T00',reference:'你好。',
   videos:[{role:'human',url:'/v1/review/media/candidates/-/S000001_P0000_T00.mp4'}],
   channels:[{key:'upload',text:'你好.',exact:true,gloss:null,extra:{}}],
   gloss_gt:null,score:null,
   meta:{signer:'0',frames:10,fps:30.0,span:10}},
  {id:'S000001_P0002_T00',reference:'你好。',
   videos:[{role:'human',url:'/v1/review/media/candidates/-/S000001_P0002_T00.mp4'}],
   channels:[{key:'upload',text:'你好吗?',exact:false,gloss:null,extra:{}}],
   gloss_gt:null,score:null,
   meta:{signer:'2',frames:12,fps:30.0,span:12}}]}]};

const TRAIN_ITEMS={key:'train',groups:[{id:'S000003_P0004_T00',title:'谢谢！',items:[
  {id:'S000003_P0004_T00',reference:'谢谢！',
   videos:[{role:'human',url:'/v1/review/media/train/-/S000003_P0004_T00.mp4'}],
   channels:[
     {key:'clip',text:'谢谢!',exact:true,gloss:null,extra:{}},
     {key:'raw',text:'谢谢!',exact:true,gloss:null,extra:{}},
     {key:'live',text:'谢谢!',exact:true,gloss:['谢谢'],extra:{}}],
   gloss_gt:'谢谢',words_exact:true,score:{beam:-0.16,kind:'length_penalized_beam_log_score_not_correctness_probability'},
   meta:{signer:'4',frames:34,duration_s:1.13,error:null}}]}]};

async function reviewHarness(){
  const elements=new Map(),puts=[];
  class Element{
    constructor(){this.listeners={};this.dataset={};this.children=[];this.hidden=false;
      this.attributes={};this.className='';this.value='';this._text='';this.src='';this.controls=false;
      this.classList={add(name){this[name+'-class']=true;},remove(name){this[name+'-class']=false;},contains(name){return !!this[name+'-class'];}};}
    get textContent(){return this._text;}
    set textContent(value){this._text=String(value);this.children=[];}   // 与 DOM 一致：置空即清空子节点
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async fire(name,event={}){for(const fn of this.listeners[name]||[])await fn({preventDefault(){},...event});}
    click(){for(const fn of this.listeners.click||[])fn({preventDefault(){}});}
    setAttribute(name,value){this.attributes[name]=value;this[name]=value;}
    getAttribute(name){return this.attributes[name];}
    removeAttribute(name){delete this.attributes[name];}
    append(...nodes){this.children.push(...nodes);}
    appendChild(node){this.children.push(node);return node;}
    before(node){this.parentBefore=node;}
    remove(){this.removed=true;}
    querySelectorAll(selector){return selector==='.item-row'
      ? this.children.flatMap(li=>li.children.filter(child=>child.className?.includes('item-row'))):[];}
    get firstChild(){return this.children[0]??null;}
    play(){return Promise.resolve();}
    pause(){}
  }
  const el=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const documentShim={getElementById:el,createElement:()=>new Element(),
    querySelectorAll:()=>[],documentElement:{setAttribute(){},dataset:{}},title:''};
  const fetchCalls=[];
  const fetchShim=async(url,options={})=>{
    fetchCalls.push({url,options});
    const path=String(url).split('?')[0];
    let body=null;
    if(path==='/v1/review/datasets')body=CATALOG;
    else if(path==='/v1/review/datasets/candidates/items')body=CANDIDATE_ITEMS;
    else if(path==='/v1/review/datasets/train/items')body=TRAIN_ITEMS;
    else if(path==='/v1/review/marks'&&options.method==='PUT'){
      const payload=JSON.parse(options.body);puts.push(payload);
      body=payload.status==='clear'?{cleared:true,key:payload.dataset+':'+payload.item_id}
        :{saved:true,mark:{...payload,updated_at:'2026-11-26T00:00:00+00:00'}};
    } else throw new Error('unexpected fetch '+path);
    return {ok:true,json:async()=>body};
  };
  const replacements={document:documentShim,fetch:fetchShim,
    window:{location:{assign(){}}}};
  const saved=Object.keys(replacements).map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]);
  for(const [key,value] of Object.entries(replacements))
    Object.defineProperty(globalThis,key,{configurable:true,writable:true,value});
  try{
    await import('../slbridge/animation/web/communication/review-app.mjs?review='+Math.random());
    await tick();await tick();await tick();
    return {el,puts,fetchCalls,
      cleanup(){setLanguage('zh');
        for(const [key,descriptor] of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}}};
  }finally{/* cleanup returned to the test */}
}

test('boot renders four dataset tabs and selects the first available one',async()=>{
  const page=await reviewHarness();
  try{
    const tabs=page.el('tabs').children;
    assert.equal(tabs.length,4);
    assert.match(tabs[0].textContent,/候选句/);
    assert.equal(tabs[0].getAttribute('aria-pressed'),'true');
    assert.match(tabs[2].children[0].textContent,/产物缺失/);  // avatar100 缺产物（计数子元素）
    assert.ok(page.el('dataset-note').textContent.includes('候选'));
    assert.equal(page.el('items').children.length,1);     // 1 句（2 个签者版本）
    assert.ok(page.el('count-note').textContent.includes('1/1'));
  }finally{page.cleanup();}
});

test('mismatch badge appears and the mismatch filter keeps the group',async()=>{
  const page=await reviewHarness();
  try{
    const row=page.el('items').children[0].children[0];
    const badges=row.children[2].children;
    assert.equal(badges[0].className.includes('bad'),true);
    assert.match(badges[0].textContent,/1\/2/);
    page.el('filter').value='mismatch';
    await page.el('filter').fire('change');
    assert.equal(page.el('items').children.length,1);
    page.el('filter').value='reviewed';
    await page.el('filter').fire('change');
    assert.equal(page.el('items').children.length,0);
    assert.equal(page.el('list-empty').hidden,false);
  }finally{page.cleanup();}
});

test('opening an entry renders channels and saving a mark PUTs the payload',async()=>{
  const page=await reviewHarness();
  try{
    const row=page.el('items').children[0].children[0];
    await row.fire('click');
    assert.equal(page.el('detail-title').textContent,'你好。');
    assert.equal(page.el('reference').textContent,'你好。');
    const channels=page.el('channels').children;
    assert.equal(channels.length,1);                      // 候选句只有一个通道
    assert.match(channels[0].children[2].textContent,/一致|不一致/);
    assert.equal(page.el('item-tabs').hidden,false);      // 两个签者版本 → 条目切换按钮
    assert.equal(page.el('stage-wrap').hidden,true);

    page.el('reviewer').value='甲';
    page.el('mark-note').value='第一句正确';
    await page.el('mark-pass').fire('click');
    await page.el('mark-save').fire('click');
    await tick();
    assert.equal(page.puts.length,1);
    assert.deepEqual(page.puts[0],{dataset:'candidates',item_id:'S000001_P0000_T00',
      status:'pass',note:'第一句正确',reviewer:'甲'});
    assert.match(page.el('mark-state').textContent,/通过/);   // 保存后显示核对结果徽标

    // 切换到签者 2 的版本，核对状态相互独立。
    await page.el('item-tabs').children[1].fire('click');
    assert.equal(page.el('mark-note').value,'');
    assert.match(page.el('mark-state').textContent,/尚未核对/);
    page.el('mark-note').value='第二句不一致';
    await page.el('mark-issue').fire('click');
    await page.el('mark-save').fire('click');
    await tick();
    assert.equal(page.puts.length,2);
    assert.equal(page.puts[1].status,'issue');
    const badges=page.el('items').children[0].children[0].children[2].children;
    assert.ok(badges.some(badge=>badge.textContent.includes('有问题')));   // 组级显示问题徽标
  }finally{page.cleanup();}
});

test('search narrows by sentence text and switching to train shows the decode score',async()=>{
  const page=await reviewHarness();
  try{
    page.el('search').value='不存在';
    await page.el('search').fire('input');
    assert.equal(page.el('items').children.length,0);
    page.el('search').value='你好';
    await page.el('search').fire('input');
    assert.equal(page.el('items').children.length,1);

    page.el('search').value='';
    await page.el('search').fire('input');
    await page.el('tabs').children[1].fire('click');      // 训练集板块
    await tick();await tick();
    assert.ok(page.el('dataset-note').textContent.includes('拟合'));
    const row=page.el('items').children[0].children[0];
    await row.fire('click');
    assert.equal(page.el('channels').children.length,3);  // clip/raw/live 三通道
    assert.equal(page.el('score-line').hidden,false);
    assert.match(page.el('score-line').textContent,/-0\.160/);
    const gloss=page.el('channels').children[2].children[3];
    assert.match(gloss.textContent,/谢谢/);               // 标注词与识别词都在
  }finally{page.cleanup();}
});

test('language switch rerenders tabs and detail placeholder into English',async()=>{
  const page=await reviewHarness();
  try{
    setLanguage('en');
    assert.equal(getLanguage(),'en');
    assert.match(page.el('tabs').children[0].textContent,/Demo candidates/);
    assert.equal(page.el('detail-title').textContent,'Select an entry');
    assert.match(page.el('dataset-note').textContent,/candidate/i);
  }finally{page.cleanup();}
});
