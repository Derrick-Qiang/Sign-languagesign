import test from 'node:test';
import assert from 'node:assert/strict';
import {resolveObjectURL} from 'node:buffer';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {RealtimeClient as ActualClient} from '../slbridge/web/communication/realtime-client.mjs';
import {LiveFrameCapture as ActualCapture} from '../slbridge/web/communication/realtime-capture.mjs';
import {fullRegion,videoRect,effectiveRegionRect} from '../slbridge/web/communication/selection.mjs';
import {demoItems} from '../slbridge/web/communication/realtime-demo.mjs';
import {t as uiText,getLanguage,initLanguage} from '../slbridge/web/communication/i18n.mjs';

async function page({captureError,realCapture=false,boundaryAcks=true,serverTrace=false,sentenceTranslation,
  glossDrafts=false,idleGating=false}={}){
  const source=await readFile(new URL('../slbridge/web/communication/realtime-app.mjs',import.meta.url),'utf8');
  const nodes=new Map(),sockets=[],timers=new Map(),transfers=[],downloads=[];let client,capture,handoff,blobCallback,clock=0,timerId=0;
  const node=()=>({dataset:{},style:{},classList:{toggle(){}},children:[],textContent:'',videoWidth:512,videoHeight:512,readyState:4,
    clientWidth:640,clientHeight:480,currentTime:0,checked:false,events:{},
    addEventListener(type,fn){this.events[type]=fn;},replaceChildren(...children){this.children=children;},
    append(...children){this.children.push(...children);},getContext:()=>({drawImage(){}}),pause(){},play:async()=>{},removeAttribute(){},
    click(){downloads.push({url:this.href,filename:this.download});},remove(){},
    load(){this.onloadedmetadata?.();},getBoundingClientRect(){return{x:0,y:0};}});
  const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
  class Socket{
    constructor(){this.readyState=0;this.bufferedAmount=0;this.sent=[];this.sequence=0;this.id='run-'+sockets.length;sockets.push(this);}
    send(value){this.sent.push(JSON.parse(value));}close(){this.readyState=3;this.onclose?.();}
    open(){this.readyState=1;this.onopen?.();}
    event(type,value={}){this.onmessage?.({data:JSON.stringify({type,protocol:'csl-realtime-v1',session_id:this.id,
      source_epoch:this.sent[0].source_epoch,sequence:this.sequence++,...value})});}
  }
  class Client extends ActualClient{constructor(options){super({...options,url:'ws://fixture',makeSocket:()=>new Socket()});client=this;}}
  class Capture{
    constructor(options){
      if(realCapture)return capture=new ActualCapture({...options,now:()=>clock,requestFrame:()=>1,cancelFrame(){},
        setTimer:fn=>{timers.set(++timerId,fn);return timerId;},clearTimer:id=>timers.delete(id),
        makeCanvas:()=>({getContext:()=>({fillRect(){},drawImage(){}}),toBlob(fn){blobCallback=fn;}})});
      this.options=options;this.active=false;capture=this;
    }
    start(){this.active=!captureError;if(captureError)this.options.onError(captureError);}
    stop(){this.active=false;}async finish(){this.active=false;return true;}
  }
  class Sender{
    constructor(options){this.options=options;this.busy=false;handoff=this;}
    send(caption){transfers.push(caption);this.busy=true;this.options.onState({status:'waiting',message:'交接中'});
      return new Promise(resolve=>{this.complete=()=>{this.busy=false;this.options.onState({status:'sent',message:'已加入对话'});resolve({added:true});};});}
    dispose(){}
  }
  const windowFixture={location:{origin:'http://127.0.0.1:8879'},addEventListener(){}};
  vm.runInNewContext(source.replace(/^import .*;\r?\n/gm,''),{t:uiText,getLanguage,initLanguage,RealtimeClient:Client,LiveFrameCapture:Capture,
    RealtimeHandoffSender:Sender,
    ScreenSource:class{close(){}},fullRegion,videoRect,effectiveRegionRect,demoItems,selectRegion(){},
    document:{getElementById:get,createElement:node,body:{append(){}},hidden:false,addEventListener(){}},navigator:{mediaDevices:{}},
    window:windowFixture,ResizeObserver:class{observe(){}},URL,Blob,console,setTimeout:()=>1,clearTimeout(){},
    fetch:async path=>({ok:true,json:async()=>path.endsWith('/demos')?{enabled:false}:{ready:true,
      features:{sampling_trace:serverTrace,sentence_translation:sentenceTranslation,gloss_drafts:glossDrafts}}})});
  await new Promise(resolve=>setImmediate(resolve));
  return {get,client,transfers,get handoff(){return handoff;},choose(name){const file=new Blob(['fixture']);file.name=name;get('file').files=[file];get('file').onchange();},
    async start(){const pending=get('start').onclick();const socket=sockets.at(-1);socket.open();socket.event('ready',
      {capabilities:{boundary_ack:boundaryAcks,sentence_translation:sentenceTranslation,idle_gating:idleGating,gloss_drafts:glossDrafts,
        ...(serverTrace?{sampling_trace_file:`sampling-${socket.id}.jsonl`}:{})}});await pending;return socket;},
    end:()=>get('video').events.ended(),capture,deliverFrame:()=>blobCallback(new Blob(['fixture'])),
    sampling:()=>JSON.parse(windowFixture.__cslRtSamplingDump()),downloads,
    watch(time){clock=time;const jobs=[...timers.values()];timers.clear();for(const fn of jobs)fn();}};
}

test('real page uses the current attempt while reviewed older captions remain in history',async()=>{
  const h=await page();h.choose('first.mp4');const old=await h.start();
  old.event('sentence',{utterance_id:0,revision:1,status:'committed',text:'上一轮确认文本',predicted_gloss:['原词']});
  h.client.confirm(h.client.snapshot().captions[0].id);
  assert.equal(h.get('sentence').textContent,'上一轮确认文本');
  h.choose('next.mp4');assert.equal(h.get('sentence').textContent,'完整表达会在这里出现');
  await h.start();assert.equal(h.get('sentence').textContent,'完整表达会在这里出现');
  assert.equal(h.client.snapshot().captions[0].confirmed,true);
  assert.equal(h.get('history').children.length,1);h.client.stop();
});

test('actual EOF handler and zero-frame native events leave a clear retry state',async()=>{
  const h=await page();h.choose('empty.mp4');const socket=await h.start();await h.end();
  assert.equal(socket.sent.at(-1).type,'finish');
  socket.event('summary',{frames_processed:0});socket.event('finished');
  assert.equal(h.get('status').dataset.error,'true');assert.match(h.get('status').textContent,/未采集.*画面/);
  assert.equal(h.get('sentence').textContent,'完整表达会在这里出现');
});

test('a synchronous first-frame error cannot be overwritten by the start continuation',async()=>{
  const h=await page({captureError:'无法读取视频画面，请重新载入后重试。'});h.choose('blocked.mp4');await h.start();
  assert.match(h.get('status').textContent,/无法读取视频画面/);
  assert.equal(h.get('status').dataset.error,'true');assert.equal(h.get('stop').disabled,true);
});

test('native error during a real pending EOF drain is not replaced by the later watchdog',async()=>{
  const h=await page({realCapture:true});h.choose('pending.mp4');const socket=await h.start();
  const ending=h.end();assert.equal(h.capture.draining,true);
  socket.event('error',{message:'服务原始错误'});h.watch(2001);await ending;
  assert.equal(h.get('status').textContent,'服务原始错误');assert.equal(h.get('status').dataset.error,'true');
  assert.equal(h.capture.draining,false);
});

test('real realtime handlers require paused confirmed captions and transfer the latest text only once at a time',async()=>{
  const h=await page();h.choose('dialogue.mp4');const socket=await h.start();
  socket.event('sentence',{utterance_id:0,revision:1,status:'committed',text:'机器原文',predicted_gloss:['原词']});
  const id=h.client.snapshot().captions[0].id;
  const join=()=>h.get('history').children[0].children[0].children.find(x=>x.textContent==='加入对话并回复');
  assert.equal(join().disabled,true);await join().onclick();assert.equal(h.transfers.length,0);
  h.client.confirm(id);assert.equal(join().disabled,true);await join().onclick();assert.equal(h.transfers.length,0);
  await h.end();assert.equal(join().disabled,true);
  socket.event('summary',{frames_processed:20});socket.event('finished');assert.equal(join().disabled,false);
  const oldButton=join();h.client.edit(id,'人工更新的文字');assert.equal(join().disabled,false);
  const first=oldButton.onclick();assert.equal(h.transfers.length,1);
  assert.equal(h.transfers[0].text,'人工更新的文字');assert.equal(h.transfers[0].original_text,'机器原文');
  assert.equal(join().disabled,true);assert.equal(h.get('start').disabled,true);
  await oldButton.onclick();assert.equal(h.transfers.length,1);h.handoff.complete();await first;
  assert.equal(join().disabled,false);assert.equal(h.client.snapshot().captions.length,1);
  assert.equal(h.client.snapshot().captions[0].confirmed,true);assert.equal(h.get('handoff-status').textContent,'已加入对话');
});
test('boundary click disables immediately and only its own receipt enables it',async()=>{
  const h=await page();h.choose('a.mp4');const socket=await h.start();
  assert.equal(h.get('boundary').disabled,false);
  h.get('boundary').onclick();
  assert.equal(h.get('boundary').disabled,true);
  assert.deepEqual(socket.sent.at(-1),{type:'boundary',request_id:1});
  socket.event('sentence',{utterance_id:0,revision:1,status:'committed',text:'好',predicted_gloss:['好']});
  socket.event('boundary_ack',{request_id:99,status:'processed',outcome:'sealed'});
  assert.equal(h.get('boundary').disabled,true);
  socket.event('boundary_ack',{request_id:1,status:'processed',outcome:'empty'});
  assert.equal(h.get('boundary').disabled,false);
});

test('boundary click while pending sends only one message',async()=>{
  const h=await page();h.choose('a.mp4');const socket=await h.start();
  h.get('boundary').onclick();h.get('boundary').onclick();
  assert.equal(socket.sent.filter(message=>message.type==='boundary').length,1);
});

test('EOF sends finish once while a boundary receipt is still pending',async()=>{
  const h=await page();h.choose('a.mp4');const socket=await h.start();
  h.get('boundary').onclick();
  await Promise.all([h.end(),h.get('finish').onclick(),h.end()]);
  assert.deepEqual(socket.sent.map(message=>message.type),['start','boundary','finish']);
  assert.equal(h.client.status,'finishing');
  socket.event('boundary_ack',{request_id:1,status:'processed',outcome:'empty'});
  socket.event('summary',{frames_processed:1});
  socket.event('finished');
  assert.equal(h.client.status,'stopped');
});

test('the pending JPEG goes before boundary, then EOF drains without waiting for a reply',async()=>{
  const h=await page({realCapture:true});h.choose('a.mp4');const socket=await h.start();
  const boundary=h.get('boundary').onclick();
  const end=h.end();
  assert.deepEqual(socket.sent.map(message=>message.type),['start']);
  h.deliverFrame();
  await Promise.all([boundary,end]);
  assert.deepEqual(socket.sent.map(message=>message.type),['start','frame','boundary','finish']);
  assert.equal(h.client.status,'finishing');
});

test('older backends receive a bare boundary and finish can still follow it',async()=>{
  const h=await page({boundaryAcks:false});h.choose('a.mp4');const socket=await h.start();
  await h.get('boundary').onclick();
  await h.end();
  assert.deepEqual(socket.sent.slice(1),[{type:'boundary'},{type:'finish'}]);
});

test('a rejected boundary unlocks the button and reports that the user can retry',async()=>{
  const h=await page();h.choose('a.mp4');const socket=await h.start();
  await h.get('boundary').onclick();
  socket.event('boundary_ack',{request_id:1,status:'rejected',outcome:'queue_limit'});
  assert.equal(h.get('boundary').disabled,false);
  assert.match(h.get('status').textContent,/分句.*重试/);
});

test('identical word updates reuse the rendered word list',async()=>{
  const h=await page();h.choose('a.mp4');const socket=await h.start();
  socket.event('word',{utterance_id:0,event_id:'0:0',status:'partial',gloss:'好'});
  const first=h.get('words').children;
  socket.event('word',{utterance_id:0,event_id:'0:0',status:'partial',gloss:'好'});
  assert.equal(h.get('words').children,first);
});

test('sampling export aligns browser and server by session and frame without storing content',async()=>{
  const h=await page({realCapture:true,serverTrace:true});
  h.choose('private-filename.mp4');h.get('sampling-trace').checked=true;
  const s=await h.start();
  assert.equal(s.sent[0].sampling_trace,true);
  assert.equal(h.get('sampling-trace').disabled,true);
  const ending=h.end();h.deliverFrame();await ending;
  s.event('ack',{frame_index:0,capture_ms:0,queue_ms:15,processing_ms:8});
  s.event('word',{utterance_id:0,event_id:'0:0',status:'final',gloss:'private-word'});
  s.event('summary',{frames_processed:1});
  s.event('finished',{sampling_trace:{status:'saved',file:'sampling-run-0.jsonl'}});
  const trace=h.sampling();
  assert.equal(trace.session_id,'run-0');
  assert.equal(trace.server_trace_file,'sampling-run-0.jsonl');
  const forFrame=trace.records.filter(row=>row.frame_index===0);
  assert.deepEqual(forFrame.map(row=>row.stage),['capture_attempt','frame_encoded','frame_sent','frame_ack']);
  assert.equal(forFrame.at(-1).queue_ms,15);
  assert.equal(trace.records.at(-1).stage,'ws_end');
  assert.doesNotMatch(JSON.stringify(trace),/private-filename|private-word/);
  assert.equal(h.get('sampling-download').disabled,false);
  h.get('sampling-download').onclick();
  const [{url,filename}]=h.downloads;
  assert.equal(filename,'sampling-browser-run-0.json');
  assert.deepEqual(JSON.parse(await resolveObjectURL(url).text()),trace);
  URL.revokeObjectURL(url);
});

test('a legacy backend still allows browser sampling without sending an unknown start field',async()=>{
  const h=await page();h.choose('a.mp4');
  h.get('sampling-trace').checked=true;
  const s=await h.start();
  assert.equal(s.sent[0].sampling_trace,undefined);
  assert.equal(h.sampling().server_trace_file,null);
  assert.equal(h.sampling().session_id,'run-0');
  h.client.stop();
});

test('words-only mode hides Chinese translation and keeps saved words after finishing',async()=>{
  const h=await page({sentenceTranslation:false});
  h.choose('example.mp4');
  const socket=await h.start();
  assert.equal(h.get('translation-results').hidden,true);
  socket.event('word',{utterance_id:0,event_id:'0:0',status:'partial',gloss:'我'});
  assert.equal(h.get('words').children[0].textContent,'我');
  socket.event('word_segment',{utterance_id:0,glosses:['我','好']});
  socket.event('word',{utterance_id:1,event_id:'1:0',status:'partial',gloss:'谢谢'});
  await h.end();
  socket.event('word_segment',{utterance_id:1,glosses:['谢谢']});
  socket.event('summary',{frames_processed:30});
  socket.event('finished');
  assert.equal(h.get('count').textContent,'2');
  assert.deepEqual(h.get('history').children.map(row=>row.children.at(-1).textContent),['谢谢','我 · 好']);
});

test('clearing saved words during recognition preserves the current words and connection',async()=>{
  const h=await page({sentenceTranslation:false});
  h.choose('example.mp4');
  const socket=await h.start();
  try{
    socket.event('word_segment',{utterance_id:0,glosses:['我']});
    socket.event('word',{utterance_id:1,event_id:'1:0',status:'partial',gloss:'好'});
    h.get('clear').onclick();
    assert.equal(h.get('count').textContent,'0');
    assert.equal(h.get('words').children[0].textContent,'好');
    assert.equal(socket.readyState,1);
  }finally{h.client.stop();}
});

test('words page signals idle and exposes segment alternatives alongside its draft status',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true,idleGating:true});
  h.choose('fixture.mp4');
  assert.equal(h.get('assistance-choice').hidden,false);
  h.get('assistance').checked=true;
  const socket=await h.start();
  try{
    assert.equal(socket.sent[0].assistance,true);
    assert.match(h.get('status').textContent,/等待手语动作/);
    socket.event('activity',{state:'active'});
    assert.match(h.get('status').textContent,/正在识别/);
    socket.event('word_segment',{utterance_id:0,glosses:['多少'],
      word_evidence:[{gloss:'多少',candidates:[{gloss:'几',probability:.2}]}]});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'unavailable',text:''});
    const row=h.get('history').children[0];
    assert.equal(row.children[1].textContent,'多少');
    assert.match(row.children[2].children[1].children[0].textContent,/多少.*几/);
    assert.match(row.children[3].textContent,/暂不可用/);
  }finally{h.client.stop();}
});

test('a legacy review response is not displayed as a polished sentence',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true});
  h.choose('fixture.mp4');
  const socket=await h.start();
  const job_id='a'.repeat(32),source_epoch=socket.sent[0].source_epoch;
  let resolve;
  h.client.fetcher=()=>new Promise(done=>resolve=done);
  try{
    socket.event('word_segment',{utterance_id:0,glosses:['护照','给','警察','要']});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'pending',job_id});
    await h.end();
    socket.event('summary',{frames_processed:30});
    socket.event('finished');
    resolve({ok:true,json:async()=>({kind:'gloss_draft',job_id,session_id:socket.id,source_epoch,
      utterance_id:0,revision:1,status:'needs_review',review_hint:'请核对句尾缺少的动作。',text:''})});
    await new Promise(done=>setImmediate(done));
    const row=h.get('history').children[0];
    assert.equal(row.children[1].textContent,'护照 · 给 · 警察 · 要');
    assert.match(row.children.at(-1).textContent,/暂不可用/);
    assert.match(row.children.at(-1).textContent,/待核对 · 请核对句尾缺少的动作。/);
    assert.equal(h.get('word-result').dataset.state,'original');
    assert.equal(h.get('recognition-state').textContent,'识别原词');
    assert.equal(h.get('polished-output').hidden,true);
    assert.match(h.get('recognition-note').textContent,/暂不可用/);
    assert.deepEqual(Array.from(h.get('words').children,node=>node.textContent),['护照','给','警察','要']);
  }finally{h.client.stop();}
});

test('live signs and revised sentences share the main result through later segments and finish',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true});
  h.choose('fixture.mp4');
  const socket=await h.start();
  const liveWord=(utterance_id,gloss)=>socket.event('word',{utterance_id,event_id:'0',status:'final',gloss});
  const words=()=>Array.from(h.get('words').children,node=>node.textContent);
  const revised=()=>h.get('polished-text').textContent;
  const job_id='a'.repeat(32), source_epoch=socket.sent[0].source_epoch;
  let resolve;
  h.client.fetcher=()=>new Promise(done=>resolve=done);
  try{
    liveWord(0,'工作');
    assert.deepEqual(words(),['工作']);
    assert.equal(h.get('polished-output').hidden,true);
    socket.event('word_segment',{utterance_id:0,glosses:['工作','环境','好']});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'pending',job_id});
    liveWord(1,'果汁');
    resolve({ok:true,json:async()=>({kind:'gloss_draft',job_id,session_id:socket.id,source_epoch,
      utterance_id:0,revision:1,status:'draft',text:'工作环境很好。'})});
    await new Promise(done=>setImmediate(done));
    assert.deepEqual(words(),['果汁']);
    assert.equal(h.get('polished-output').hidden,false);
    assert.equal(revised(),'工作环境很好。');
    assert.match(h.get('polished-label').textContent,/第 1 段/);
    assert.equal(h.get('history').children[0].children[1].textContent,'工作 · 环境 · 好');

    socket.event('word_segment',{utterance_id:1,glosses:['果汁','做好']});
    const final_job='b'.repeat(32);
    let resolveFinal;
    h.client.fetcher=()=>new Promise(done=>resolveFinal=done);
    socket.event('assistance',{kind:'gloss_draft',utterance_id:1,revision:1,status:'pending',job_id:final_job});
    assert.deepEqual(words(),['果汁','做好']);
    assert.equal(revised(),'工作环境很好。');
    assert.match(h.get('recognition-note').textContent,/正在润色/);
    await h.end();
    socket.event('summary',{frames_processed:30});
    socket.event('finished');
    resolveFinal({ok:true,json:async()=>({kind:'gloss_draft',job_id:final_job,session_id:socket.id,source_epoch,
      utterance_id:1,revision:1,status:'draft',text:'果汁做好了。'})});
    await new Promise(done=>setImmediate(done));
    assert.deepEqual(words(),['果汁','做好']);
    assert.equal(revised(),'果汁做好了。');
    assert.equal(h.get('history').children[0].children.at(-1).textContent,'润色结果 · 果汁做好了。');
  }finally{h.client.stop();}
});

test('a legacy review hint cannot displace an earlier polished result',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true});
  h.choose('fixture.mp4');
  const socket=await h.start();
  try{
    socket.event('word_segment',{utterance_id:0,glosses:['工作']});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'draft',text:'工作很好。'});
    socket.event('word_segment',{utterance_id:1,glosses:['热','西瓜','钱']});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:1,revision:1,status:'needs_review',
      review_hint:'请核对“钱”的意思。',text:''});
    assert.equal(h.get('polished-text').textContent,'工作很好。');
    assert.match(h.get('polished-label').textContent,/第 1 段.*润色结果/);
    assert.match(h.get('polished-source').textContent,/工作/);
    assert.deepEqual(Array.from(h.get('words').children,node=>node.textContent),['热','西瓜','钱']);
    assert.match(h.get('history').children[0].children.at(-1).textContent,/暂不可用/);
  }finally{h.client.stop();}
});

test('selecting a new source clears the previous revision from the main result',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true});
  h.choose('first.mp4');
  const old=await h.start();
  try{
    old.event('word_segment',{utterance_id:0,glosses:['工作']});
    old.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'draft',text:'工作很好。'});
    assert.equal(h.get('polished-output').hidden,false);
    h.choose('second.mp4');
    const next=await h.start();
    assert.equal(h.get('polished-output').hidden,true);
    next.event('word',{utterance_id:0,event_id:'0:0',status:'partial',gloss:'果汁'});
    assert.equal(h.get('polished-output').hidden,true);
    assert.equal(h.get('words').children[0].textContent,'果汁');
  }finally{h.client.stop();}
});

test('an older late revision cannot displace a newer revised segment in the main result',async()=>{
  const h=await page({sentenceTranslation:false,glossDrafts:true});
  h.choose('fixture.mp4');
  const socket=await h.start();
  try{
    socket.event('word_segment',{utterance_id:0,glosses:['工作']});
    socket.event('word_segment',{utterance_id:1,glosses:['果汁']});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:1,revision:1,status:'draft',text:'果汁做好了。'});
    socket.event('assistance',{kind:'gloss_draft',utterance_id:0,revision:1,status:'draft',text:'工作很好。'});
    assert.equal(h.get('polished-text').textContent,'果汁做好了。');
    assert.match(h.get('polished-label').textContent,/第 2 段/);
    assert.equal(h.get('history').children[1].children.at(-1).textContent,'润色结果 · 工作很好。');
  }finally{h.client.stop();}
});
